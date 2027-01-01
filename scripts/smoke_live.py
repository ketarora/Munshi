"""Live smoke test against a running API (default http://127.0.0.1:8000).

Run: .venv/Scripts/python.exe scripts/smoke_live.py
Remote: MUNSHI_SMOKE_BASE=https://your-api-host .venv/Scripts/python.exe scripts/smoke_live.py
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("MUNSHI_SMOKE_BASE", "http://127.0.0.1:8000").rstrip("/")


def call(
    method: str,
    path: str,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
    expect: int = 200,
) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            status = resp.status
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        status = exc.code
        payload = json.loads(exc.read().decode("utf-8"))
    if status != expect:
        raise SystemExit(f"FAIL {method} {path}: expected {expect}, got {status}: {payload}")
    return payload


def check(cond: bool, label: str) -> None:
    if not cond:
        raise SystemExit(f"FAIL {label}")
    print(f"ok  {label}")


def main() -> None:
    health = call("GET", "/api/health")
    check(
        health["ok"] is True and health["audit_ok"] is True,
        f"health ok (biller={health['biller']}/{health['biller_mode']}, "
        f"payments={health['payments_adapter']}/{health['payments_mode']})",
    )
    ready = call("GET", "/api/ready")
    check(ready["ready"] is True, f"ready ok ({ready['audit_entries']} audit entries)")

    call("POST", "/api/demo/reset")
    print("ok  demo reset")

    login = call("POST", "/api/auth/login", {"phone": "9898989898", "otp": "246810"})
    token = login["token"]
    check(bool(token), "child login returns session token")
    auth = {"X-Munshi-Token": token}

    me = call("GET", "/api/auth/me", headers=auth)
    check(
        me["auth_mode"] == "session" and me["family"]["id"] == "fam_devi",
        "session auth active for Devi family",
    )

    boot = call("GET", "/api/console/bootstrap", headers=auth)
    check(boot["auth_mode"] == "session", "bootstrap reports session auth_mode")
    check(
        boot["modes"]["biller_mode"] == "SIMULATED",
        f"biller is {boot['modes']['biller']}/{boot['modes']['biller_mode']}",
    )

    link = call(
        "POST",
        "/api/console/bills/link",
        {"biller": "mobile", "account_no": "SMOKE-12345"},
        headers=auth,
    )
    check(link["linked"]["account_no"] == "SMOKE-12345", "bill account linked (mobile SMOKE-12345)")
    mobile = next((b for b in link["bills"] if b["biller"] == "mobile"), None)
    check(mobile is not None and mobile["amount_paise"] == 29900, "mobile bill materialised at 29900 paise")

    sync = call("POST", "/api/console/bills/sync", headers=auth)
    check(
        sync["synced"] >= 1 and sync["mode"] == "SIMULATED",
        f"bills sync returned {sync['synced']} due bill(s) from {sync['adapter']}/{sync['mode']}",
    )

    start = call("POST", "/api/calls/start", {"caller_number": "9812345678"})
    call_id = start["call_id"]
    check(start.get("verified") is True, "parent call verified")
    turn = call("POST", f"/api/calls/{call_id}/turn", {"text": "bijli ka bill bharna hai"})
    check(
        turn["decision"] == "AUTO_EXECUTE",
        f"readback decision {turn['decision']} with rule {turn['trace']['policy']['rule']}",
    )
    check(
        turn["trace"]["resolved"]["amount_paise"] == 124000,
        "bijli amount 124000 paise resolved from bill store",
    )
    yes = call("POST", f"/api/calls/{call_id}/dtmf", {"key": "1"})
    check(
        yes["decision"] == "AUTO_EXECUTE" and yes["txn"]["state"] == "SUCCEEDED",
        f"DTMF 1 confirmed payment: txn {yes['txn']['state']}",
    )

    bills = call("GET", "/api/console/bills", headers=auth)
    check(any(h["biller"] == "bijli" for h in bills["history"]), f"paid history has {len(bills['history'])} record(s)")
    check(len(bills["accounts"]) == 1, "one linked bill account stored")

    trace = call("GET", f"/api/calls/{call_id}/trace", headers=auth)
    check(
        trace["audit"]["ok"] is True and len(trace["turns"]) == 2,
        "call trace stored with 2 turns and audit ok",
    )

    # Saved beneficiaries: two Ramus are seeded; a transfer asks which one.
    boot = call("GET", "/api/console/bootstrap", headers=auth)
    ramus = [b for b in boot["beneficiaries"] if b["name"] == "Ramu"]
    check(len(ramus) == 2, "two saved Ramu beneficiaries are present")

    start = call("POST", "/api/calls/start", {"caller_number": "9812345678"})
    call_id = start["call_id"]
    ask = call("POST", f"/api/calls/{call_id}/turn", {"text": "Ramu ko 100 bhejo"})
    check(ask["decision"] == "CLARIFY", f"ambiguous Ramu asks to choose ({ask['decision']})")
    options = ask["trace"]["disambiguation"]["options"]
    check(len(options) == 2, f"disambiguation lists {len(options)} Ramu options")
    pick = call("POST", f"/api/calls/{call_id}/dtmf", {"key": "1"})
    check(pick["decision"] == "AUTO_EXECUTE", f"chosen Ramu enters read-back ({pick['decision']})")
    sent = call("POST", f"/api/calls/{call_id}/dtmf", {"key": "1"})
    check(
        sent["txn"]["state"] == "SUCCEEDED" and sent["txn"]["amount_paise"] == 10000,
        f"saved-payee transfer settled in SIMULATED ledger: {sent['txn']['state']}",
    )

    # English paraphrase: "send 50 rupees to Dudhwala" finds the saved label.
    start = call("POST", "/api/calls/start", {"caller_number": "9812345678"})
    call_id = start["call_id"]
    ask = call("POST", f"/api/calls/{call_id}/turn", {"text": "send 50 rupees to Dudhwala please"})
    check(
        ask["decision"] == "AUTO_EXECUTE" and "Ramu (Dudhwala)" in ask["reply"],
        f"English paraphrase resolves saved label: {ask['decision']}",
    )
    pick = call("POST", f"/api/calls/{call_id}/dtmf", {"key": "1"})
    check(pick["txn"]["state"] == "SUCCEEDED", "short spoken phrase confirms read-back")

    # Demo BBPS-style meter catalog: add a meter, then remove it.
    catalog = call("GET", "/api/billers/catalog")
    check(len(catalog["catalog"]) >= 6, f"biller catalog has {len(catalog['catalog'])} demo boards")
    added = call(
        "POST",
        "/api/console/billers",
        {
            "biller_code": "MSEDCL",
            "nickname": "Smoke Meter",
            "customer_params": {"consumer_no": "170001234567", "bu_code": "4110"},
        },
        headers=auth,
    )
    meter_id = added["biller"]["id"]
    check(added["biller"]["biller_code"] == "MSEDCL", "MSEDCL demo meter saved with validated params")
    boot = call("GET", "/api/console/bootstrap", headers=auth)
    check(any(fb["id"] == meter_id for fb in boot["family_billers"]), "saved meter appears in console")
    removed = call("DELETE", f"/api/console/billers/{meter_id}", headers=auth)
    check(removed["deleted"] is True, "saved meter deleted")

    out = call("POST", "/api/auth/logout", headers=auth)
    check(out["ok"] is True, "logout revokes session")
    expired = call("GET", "/api/auth/me", headers=auth, expect=401)
    check("detail" in expired, "revoked token is rejected (401)")
    print("SMOKE PASS")


if __name__ == "__main__":
    main()
