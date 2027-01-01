from __future__ import annotations

from fastapi.testclient import TestClient

from conftest import CHILD_TOKEN, OTHER_CHILD_TOKEN, PARENT_NUMBER


def _headers(token: str = CHILD_TOKEN) -> dict[str, str]:
    return {"x-munshi-token": token}


def test_bbps_catalog_and_param_validation(client: TestClient) -> None:
    cat = client.get("/api/billers/catalog")
    assert cat.status_code == 200
    codes = {item["code"] for item in cat.json()["catalog"]}
    assert {"MSEDCL", "BESCOM", "JVVNL", "BRPL", "DJB", "AIRTEL_POSTPAID"} <= codes

    bad = client.post(
        "/api/console/billers",
        headers=_headers(),
        json={
            "biller_code": "MSEDCL",
            "nickname": "Ghar ka Bijli",
            "customer_params": {"consumer_no": "123", "bu_code": "41"},
        },
    )
    assert bad.status_code == 422

    ok = client.post(
        "/api/console/billers",
        headers=_headers(),
        json={
            "biller_code": "MSEDCL",
            "nickname": "Ghar ka Bijli",
            "customer_params": {"consumer_no": "170001234567", "bu_code": "4110"},
            "amount_rupees": 1240,
        },
    )
    assert ok.status_code == 200
    assert ok.json()["biller"]["biller_code"] == "MSEDCL"
    assert ok.json()["biller"]["amount_paise"] == 124000


def test_multi_ramu_disambiguation_dtmf_and_cap(client: TestClient) -> None:
    b1 = client.post(
        "/api/console/beneficiaries",
        headers=_headers(),
        json={
            "name": "Ramu",
            "label": "Dudhwala",
            "upi_id": "ramu.milk@okaxis",
            "per_txn_cap_rupees": 1000,
            "daily_cap_rupees": 2000,
        },
    )
    b2 = client.post(
        "/api/console/beneficiaries",
        headers=_headers(),
        json={
            "name": "Ramu",
            "label": "Driver",
            "upi_id": "ramu.driver@okicici",
            "per_txn_cap_rupees": 1500,
            "daily_cap_rupees": 3000,
        },
    )
    assert b1.status_code == 200 and b2.status_code == 200

    call = client.post("/api/calls/start", json={"caller_number": PARENT_NUMBER}).json()
    call_id = call["call_id"]

    # Ambiguous request triggers disambiguation prompt
    t1 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Ramu ko 500 bhejo"}).json()
    assert t1["decision"] == "CLARIFY"
    assert "Dudhwala" in t1["reply"] and "Driver" in t1["reply"]
    opts = t1["trace"]["disambiguation"]["options"]
    assert len(opts) == 2

    # Choose option 1 via DTMF -> enters readback for option 1 ₹500
    t2 = client.post(f"/api/calls/{call_id}/dtmf", json={"key": "1"}).json()
    assert t2["decision"] == "AUTO_EXECUTE"
    assert opts[0]["title"] in t2["reply"]
    assert t2["txn"]["state"] == "AWAITING_READBACK"

    # Confirm via DTMF 1 -> executes transfer
    t3 = client.post(f"/api/calls/{call_id}/dtmf", json={"key": "1"}).json()
    assert t3["txn"]["state"] == "SUCCEEDED"
    assert t3["txn"]["amount_paise"] == 50000

    # Over beneficiary cap (₹1,500 > Dudhwala's ₹1,000 cap) -> requires child approval
    t4 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Ramu ko 1500 bhejo"}).json()
    assert t4["decision"] == "CLARIFY"
    t5 = client.post(f"/api/calls/{call_id}/turn", json={"text": "dudhwala"}).json()
    assert t5["decision"] == "REQUIRE_CHILD_APPROVAL"
    assert t5["trace"]["policy"]["rule"] == "P-PER-TXN-CAP"

    # Unregistered payee still blocked by unsupported_transfer
    t6 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Kallu ko 500 bhejo"}).json()
    assert t6["decision"] == "REJECT"


def test_multi_meter_biller_disambiguation(client: TestClient) -> None:
    m1 = client.post(
        "/api/console/billers",
        headers=_headers(),
        json={
            "biller_code": "MSEDCL",
            "nickname": "Ghar ka Bijli",
            "customer_params": {"consumer_no": "170001234567", "bu_code": "4110"},
            "amount_rupees": 1240,
        },
    )
    m2 = client.post(
        "/api/console/billers",
        headers=_headers(),
        json={
            "biller_code": "BESCOM",
            "nickname": "Dukaan ka Bijli",
            "customer_params": {"account_id": "9012345678"},
            "amount_rupees": 1420,
        },
    )
    assert m1.status_code == 200 and m2.status_code == 200

    call = client.post("/api/calls/start", json={"caller_number": PARENT_NUMBER}).json()
    call_id = call["call_id"]

    t1 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Bijli ka bill bhar do"}).json()
    assert t1["decision"] == "CLARIFY"
    assert "Ghar ka Bijli" in t1["reply"] and "Dukaan ka Bijli" in t1["reply"]
    opts = t1["trace"]["disambiguation"]["options"]
    assert len(opts) == 2

    t2 = client.post(f"/api/calls/{call_id}/dtmf", json={"key": "2"}).json()
    assert t2["decision"] == "AUTO_EXECUTE"
    expected_name = opts[1]["title"].split(" (")[0]
    assert expected_name in t2["reply"]
    expected_paise = 142000 if "Dukaan" in expected_name else 124000
    assert t2["txn"]["amount_paise"] == expected_paise

    t3 = client.post(f"/api/calls/{call_id}/dtmf", json={"key": "1"}).json()
    assert t3["txn"]["state"] == "SUCCEEDED"

    # Now only 1 unpaid bijli meter remains, so next bijli bill resolves directly
    snap = client.get("/api/console/bootstrap", headers=_headers()).json()
    assert len(snap["family_billers"]) == 1
    assert snap["family_billers"][0]["id"] == opts[0]["id"]
    # The legacy seeded bijli bill is hidden while a saved meter owns the category.
    assert all(bill["biller"] != "bijli" for bill in snap["bills"])

    t4 = client.post(f"/api/calls/{call_id}/turn", json={"text": "bijli ka bill bharna hai"}).json()
    assert t4["decision"] == "AUTO_EXECUTE"
    assert t4["txn"]["amount_paise"] == 124000
    t5 = client.post(f"/api/calls/{call_id}/dtmf", json={"key": "1"}).json()
    assert t5["txn"]["state"] == "SUCCEEDED"

    # All saved meters are paid. The call must refuse; it must not fall back to
    # the legacy demo bill.
    t6 = client.post(f"/api/calls/{call_id}/turn", json={"text": "bijli ka bill bharna hai"}).json()
    assert t6["decision"] == "REJECT"
    assert "koi bill nahi mil raha" in t6["reply"]
    assert "failure" not in str(t6.get("txn"))


def test_demo_seed_has_two_saved_ramus_and_daily_cap_applies(client: TestClient) -> None:
    snap = client.get("/api/console/bootstrap", headers=_headers()).json()
    names = [(b["name"], b["label"]) for b in snap["beneficiaries"]]
    assert ("Ramu", "Dudhwala") in names and ("Ramu", "Driver") in names

    # Add a fresh beneficiary with a tight daily cap
    added = client.post(
        "/api/console/beneficiaries",
        headers=_headers(),
        json={
            "name": "Mohan",
            "label": "Presswala",
            "upi_id": "mohan.press@okaxis",
            "per_txn_cap_rupees": 1000,
            "daily_cap_rupees": 1000,
        },
    )
    assert added.status_code == 200

    call_id = client.post("/api/calls/start", json={"caller_number": PARENT_NUMBER}).json()["call_id"]
    t1 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Mohan ko 600 bhejo"}).json()
    assert t1["decision"] == "AUTO_EXECUTE"
    assert t1["txn"]["state"] == "AWAITING_READBACK"
    t2 = client.post(f"/api/calls/{call_id}/dtmf", json={"key": "1"}).json()
    assert t2["txn"]["state"] == "SUCCEEDED"
    assert t2["txn"]["amount_paise"] == 60000

    # Another 500 would cross Mohan's daily cap of 1000 -> child approval
    t3 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Mohan ko 500 bhejo"}).json()
    assert t3["decision"] == "REQUIRE_CHILD_APPROVAL"
    assert t3["trace"]["policy"]["rule"] == "P-DAILY-CAP"
    assert t3["trace"]["policy"]["input"]["beneficiary_daily_cap"] == 100000


def test_ambiguous_name_never_picks_an_option_by_itself(client: TestClient) -> None:
    call_id = client.post("/api/calls/start", json={"caller_number": PARENT_NUMBER}).json()["call_id"]
    t1 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Ramu ko 500 bhejo"}).json()
    assert t1["decision"] == "CLARIFY"

    # Repeating the same ambiguous request must ask again, not pick the first Ramu.
    t2 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Ramu ko 600 bhejo"}).json()
    assert t2["decision"] == "CLARIFY"
    assert t2["txn"] is None
    assert "Ramu (Dudhwala)" in t2["reply"] and "Ramu (Driver)" in t2["reply"]

    # The role label is distinguishing and selects exactly one Ramu.
    t3 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Driver"}).json()
    assert t3["decision"] == "AUTO_EXECUTE"
    assert "Ramu (Driver)" in t3["reply"]
    assert t3["txn"]["state"] == "AWAITING_READBACK"


def test_tenant_idor_isolation_for_billers_and_beneficiaries(client: TestClient) -> None:
    biller = client.post(
        "/api/console/billers",
        headers=_headers(CHILD_TOKEN),
        json={
            "biller_code": "JVVNL",
            "nickname": "Jaipur Ghar",
            "customer_params": {"k_number": "210456789012"},
        },
    ).json()["biller"]
    ben = client.post(
        "/api/console/beneficiaries",
        headers=_headers(CHILD_TOKEN),
        json={
            "name": "Ramu",
            "label": "Dudhwala",
            "upi_id": "ramu@okaxis",
            "per_txn_cap_rupees": 1000,
            "daily_cap_rupees": 2000,
        },
    ).json()["beneficiary"]

    del_biller = client.delete(f"/api/console/billers/{biller['id']}", headers=_headers(OTHER_CHILD_TOKEN))
    del_ben = client.delete(f"/api/console/beneficiaries/{ben['id']}", headers=_headers(OTHER_CHILD_TOKEN))
    assert del_biller.status_code == 404
    assert del_ben.status_code == 404
