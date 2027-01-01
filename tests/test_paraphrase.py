"""Paraphrase tolerance: same meaning in Hindi, Hinglish and English.

The rule parser must understand meaning, not one fixed sentence. These tests
cover different word orders, synonyms, spoken amounts and general saved payees
(Ramu is only an example).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from munshi.nlu import RuleUnderstanding, parse_amount_rupees
from munshi.text import name_key

from conftest import CHILD_TOKEN, PARENT_NUMBER


def _headers(token: str = CHILD_TOKEN) -> dict[str, str]:
    return {"x-munshi-token": token}


@pytest.mark.parametrize(
    "text,intent,biller",
    [
        ("bijli ka bill jama kar do", "pay_bill", "bijli"),
        ("बिजली का बिल जमा कर दो", "pay_bill", "bijli"),
        ("please clear my electricity bill", "pay_bill", "bijli"),
        ("light bill bhar do", "pay_bill", "bijli"),
        ("mera bijli bill chuka kar do", "pay_bill", "bijli"),
        ("water bill settle kar do", "pay_bill", "paani"),
        ("मोबाइल का बिल चुका दो", "pay_bill", "mobile"),
        ("mobile recharge kar do", "pay_bill", "mobile"),
        ("bijli ka bill paid kar do", "pay_bill", "bijli"),
        ("gas cylinder book kar do", "book_gas_cylinder", None),
        ("lpg cylinder book karo", "book_gas_cylinder", None),
        ("गैस सिलेंडर मंगवा दो", "book_gas_cylinder", None),
        ("cylinder khatam ho gaya", "book_gas_cylinder", None),
        ("medicine refill kar do", "refill_medicine", None),
        ("dawai khatam ho gayi", "refill_medicine", None),
        ("दवाई मंगवा दो", "refill_medicine", None),
        ("tell rohit i am fine", "message_child", None),
        ("message beta that i reached", "message_child", None),
        ("beta ko bata do main theek hoon", "message_child", None),
        ("बेटा को बता दो", "message_child", None),
        ("what can you do", "help", None),
        ("how does this work", "help", None),
        ("repeat please", "repeat", None),
        ("फिर से बोलो", "repeat", None),
        ("pause karo", "pause", None),
        ("ruko", "pause", None),
        ("Ramu ko mat bhejo", "deny", None),
        ("bhejna mat", "deny", None),
        ("रामू को मत भेजो", "deny", None),
    ],
)
def test_paraphrases_keep_their_meaning(text: str, intent: str, biller: str | None) -> None:
    proposal = RuleUnderstanding().understand(text)
    assert proposal.intent == intent, f"{text!r} -> {proposal.intent}"
    if biller:
        assert proposal.slots.get("biller") == biller


@pytest.mark.parametrize(
    "text,payee,amount",
    [
        ("send 500 rupees to ramu", "ramu", 500),
        ("send 500 rupees to Ramu please", "ramu", 500),
        ("transfer 500 to Ramu", "ramu", 500),
        ("500 rupaye ramu ko bhej do", "ramu", 500),
        ("Ramu ke liye 500 bhejo", "ramu", 500),
        ("ramu ko paanch sau rupaye bhejo", "ramu", 500),
        ("रामू को ५०० रुपये भेज दो", "रामू", 500),
        ("sharma ji ko 500 rupaye bhej de", "sharma ji", 500),
        ("Ramu ko paise bhej do", "ramu", None),
        ("send money to ramu", "ramu", None),
    ],
)
def test_transfer_phrases_extract_payee_and_amount(
    text: str, payee: str | None, amount: int | None
) -> None:
    proposal = RuleUnderstanding().understand(text)
    assert proposal.intent == "unsupported_transfer"
    assert proposal.slots.get("payee") == payee
    assert proposal.slots.get("amount_rupees") == amount


@pytest.mark.parametrize(
    "text,expected",
    [
        ("500", 500),
        ("1,000", 1000),
        ("Rs 500", 500),
        ("₹250", 250),
        ("५००", 500),
        ("paanch sau", 500),
        ("do sau", 200),
        ("do hazaar", 2000),
        ("ek hazaar paanch sau", 1500),
        ("bhej do", None),
        ("paise bhej do", None),
    ],
)
def test_spoken_amounts(text: str, expected: int | None) -> None:
    assert parse_amount_rupees(text) == expected


def test_transliteration_keys_match_hindi_and_roman_names() -> None:
    assert name_key("रामू") == name_key("Ramu") == "ramu"
    assert name_key("सुनीता") == name_key("Sunita")
    assert name_key("मोहन") == name_key("Mohan") == "mohan"
    # Schwa differences are handled by fuzzy token matching
    assert name_key("दूधवाला").startswith("dudh") and name_key("Dudhwala").startswith("dudh")


def test_general_payees_not_only_ramu(client: TestClient) -> None:
    # Two different Mohans + one Sunita. Any saved name follows the same flow.
    for name, label, upi, cap in [
        ("Mohan", "Presswala", "mohan.press@okaxis", 1000),
        ("Mohan", "Electrician", "mohan.elec@okaxis", 1000),
        ("Sunita", "Maid", "sunita.maid@okaxis", 1000),
    ]:
        res = client.post(
            "/api/console/beneficiaries",
            headers=_headers(),
            json={
                "name": name, "label": label, "upi_id": upi,
                "per_txn_cap_rupees": cap, "daily_cap_rupees": cap * 2,
            },
        )
        assert res.status_code == 200

    call_id = client.post("/api/calls/start", json={"caller_number": PARENT_NUMBER}).json()["call_id"]

    # Two Mohans -> ask which one
    t1 = client.post(f"/api/calls/{call_id}/turn", json={"text": "send 300 rupees to Mohan"}).json()
    assert t1["decision"] == "CLARIFY"
    assert "Mohan (Presswala)" in t1["reply"] and "Mohan (Electrician)" in t1["reply"]

    # Pick by role label, then confirm with an English yes phrase
    t2 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Electrician"}).json()
    assert t2["decision"] == "AUTO_EXECUTE"
    assert "Mohan (Electrician) ko 300 rupaye" in t2["reply"]
    t3 = client.post(f"/api/calls/{call_id}/turn", json={"text": "yes bhej do"}).json()
    assert t3["txn"]["state"] == "SUCCEEDED"
    assert t3["txn"]["amount_paise"] == 30000

    # Single match without amount -> asks amount, accepts spoken words
    t4 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Sunita ke liye bhejo"}).json()
    assert t4["decision"] == "CLARIFY"
    assert "kitne rupaye" in t4["reply"]
    t5 = client.post(f"/api/calls/{call_id}/turn", json={"text": "do sau"}).json()
    assert t5["decision"] == "AUTO_EXECUTE"
    assert t5["txn"]["amount_paise"] == 20000
    t6 = client.post(f"/api/calls/{call_id}/turn", json={"text": "haan bhej do"}).json()
    assert t6["txn"]["state"] == "SUCCEEDED"


def test_hindi_voice_selects_ramu_by_role_and_understands_bill_phrasing(client: TestClient) -> None:
    call_id = client.post("/api/calls/start", json={"caller_number": PARENT_NUMBER}).json()["call_id"]
    t1 = client.post(
        f"/api/calls/{call_id}/turn", json={"text": "रामू को ५०० रुपये भेज दो"}
    ).json()
    assert t1["decision"] == "CLARIFY"
    assert len(t1["trace"]["disambiguation"]["options"]) == 2

    # Hindi role word "दूधवाला" matches saved label "Dudhwala"
    t2 = client.post(f"/api/calls/{call_id}/turn", json={"text": "दूधवाला"}).json()
    assert t2["decision"] == "AUTO_EXECUTE"
    assert "Ramu (Dudhwala) ko 500 rupaye" in t2["reply"]
    t3 = client.post(f"/api/calls/{call_id}/turn", json={"text": "हाँ भेज दो"}).json()
    assert t3["txn"]["state"] == "SUCCEEDED"
    assert t3["txn"]["amount_paise"] == 50000

    # Bill paraphrases reach the same seeded bill
    t4 = client.post(
        f"/api/calls/{call_id}/turn", json={"text": "बिजली का बिल जमा कर दो"}
    ).json()
    assert t4["decision"] == "AUTO_EXECUTE"
    assert t4["txn"]["amount_paise"] == 124000


def test_typo_and_cancel_during_readback(client: TestClient) -> None:
    call_id = client.post("/api/calls/start", json={"caller_number": PARENT_NUMBER}).json()["call_id"]

    # Misspelt role label still finds the single matching saved payee
    t1 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Dudhvala ko 250 bhejo"}).json()
    assert t1["decision"] == "AUTO_EXECUTE"
    assert "Ramu (Dudhwala)" in t1["reply"]
    assert t1["txn"]["amount_paise"] == 25000

    t2 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Ramu ko mat bhejo"}).json()
    assert t2["decision"] == "REJECT"
    assert t2["txn"]["state"] == "CANCELLED"
