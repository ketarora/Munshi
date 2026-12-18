"""Scale-up tests: sessions, onboarding, tenant-scoped audit, persistent ledger, ops."""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from munshi.adapters.fakes import PersistentLedger
from munshi.config import Settings
from munshi.domain import TxnState
from munshi.orchestrator import DbRateLimiter, Orchestrator
from munshi.service import create_app

from conftest import CHILD_TOKEN, OTHER_CHILD_TOKEN, auth


def test_login_session_flow_and_logout(client) -> None:
    bad = client.post("/api/auth/login", json={"phone": "9898989898", "otp": "000000"})
    assert bad.status_code == 401

    ok = client.post("/api/auth/login", json={"phone": "9898989898", "otp": "246810"})
    assert ok.status_code == 200
    token = ok.json()["token"]
    assert token.startswith("mns_")
    assert ok.json()["family"]["id"] == "fam_devi"

    headers = {"X-Munshi-Token": token}
    boot = client.get("/api/console/bootstrap", headers=headers)
    assert boot.status_code == 200
    assert boot.json()["auth_mode"] == "session"
    assert client.get("/api/auth/me", headers=headers).json()["auth_mode"] == "session"

    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/console/bootstrap", headers=headers).status_code == 401


def test_login_is_rate_limited(client) -> None:
    for _ in range(5):
        response = client.post("/api/auth/login", json={"phone": "9898989898", "otp": "111111"})
        assert response.status_code == 401
    blocked = client.post("/api/auth/login", json={"phone": "9898989898", "otp": "246810"})
    assert blocked.status_code == 429


def test_demo_tokens_can_be_disabled(db, clock) -> None:
    settings = Settings(allow_demo_tokens=False)
    app = create_app(db=db, clock=clock, settings=settings)
    with TestClient(app) as test_client:
        assert test_client.get("/api/console/bootstrap", headers=auth(CHILD_TOKEN)).status_code == 401
        login = test_client.post("/api/auth/login", json={"phone": "9898989898", "otp": "246810"})
        assert login.status_code == 200
        token = login.json()["token"]
        assert test_client.get(
            "/api/console/bootstrap", headers={"X-Munshi-Token": token}
        ).status_code == 200


def test_local_network_cors_preflight_is_allowed(client) -> None:
    response = client.options(
        "/api/console/bootstrap",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-munshi-token,content-type",
            "Access-Control-Request-Private-Network": "true",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-private-network"] == "true"
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"


def test_onboarding_creates_a_working_family(client) -> None:
    payload = {
        "family_name": "Verma family",
        "parent_name": "Savitri Verma",
        "parent_phone": "9123456780",
        "child_name": "Neha Verma",
        "child_phone": "9123456781",
        "monthly_rupees": 4000,
        "per_txn_rupees": 1500,
    }
    created = client.post("/api/onboarding/family", json=payload)
    assert created.status_code == 200
    body = created.json()
    assert body["family_name"] == "Verma family"
    assert body["limits"]["monthly_cap_paise"] == 400000

    headers = {"X-Munshi-Token": body["token"]}
    boot = client.get("/api/console/bootstrap", headers=headers).json()
    assert boot["family"]["name"] == "Verma family"
    assert boot["limits"]["per_txn_cap_paise"] == 150000
    assert boot["parent"]["name"] == "Savitri Verma"

    assert client.post("/api/onboarding/family", json=payload).status_code == 409

    start = client.post("/api/calls/start", json={"caller_number": "9123456780"}).json()
    assert start["verified"] is True
    turn = client.post(
        f"/api/calls/{start['call_id']}/turn",
        json={"text": "beta ko bata do dawai khatam ho gayi"},
    ).json()
    assert turn["decision"] == "AUTO_EXECUTE"


def test_onboarding_rejects_bad_input(client) -> None:
    base = {
        "family_name": "Bad family",
        "parent_name": "A",
        "parent_phone": "12345",
        "child_name": "B",
        "child_phone": "9123456799",
        "monthly_rupees": 1000,
        "per_txn_rupees": 500,
    }
    assert client.post("/api/onboarding/family", json=base).status_code == 422
    same = {**base, "parent_phone": "9123456798", "child_phone": "9123456798"}
    assert client.post("/api/onboarding/family", json=same).status_code == 422
    over = {**base, "parent_phone": "9123456797", "child_phone": "9123456796",
            "monthly_rupees": 500, "per_txn_rupees": 900}
    assert client.post("/api/onboarding/family", json=over).status_code == 422


def test_audit_rows_are_tenant_scoped(client) -> None:
    start = client.post("/api/calls/start", json={"caller_number": "9812345678"}).json()
    client.post(f"/api/calls/{start['call_id']}/turn", json={"text": "bijli ka bill bharna hai"})

    devi = client.get("/api/audit", headers=auth(CHILD_TOKEN)).json()
    sharma = client.get("/api/audit", headers=auth(OTHER_CHILD_TOKEN)).json()
    assert devi["rows"]
    assert all(row["family_id"] == "fam_devi" for row in devi["rows"])
    assert sharma["rows"] == []

    trace = client.get(f"/api/calls/{start['call_id']}/trace", headers=auth(CHILD_TOKEN)).json()
    assert all(row["family_id"] == "fam_devi" for row in trace["audit_rows"])


def test_persistent_ledger_idempotency_survives_restart(db) -> None:
    first = PersistentLedger(db)
    one = first.charge(
        family_id="fam_devi", capability="pay_bill", payee="bijli",
        amount_paise=124000, idempotency_key="key-1", description="Bijli bill",
    )
    second = PersistentLedger(db)
    two = second.charge(
        family_id="fam_devi", capability="pay_bill", payee="bijli",
        amount_paise=124000, idempotency_key="key-1", description="Bijli bill",
    )
    assert one.reference == two.reference
    count = db.conn.execute("SELECT COUNT(*) AS n FROM ledger_entries").fetchone()["n"]
    assert count == 1


def test_db_rate_limiter_is_shared_across_instances(db, clock) -> None:
    a = DbRateLimiter(db, clock)
    b = DbRateLimiter(db, clock)
    assert a.allow("bucket", 2, 60) is True
    assert b.allow("bucket", 2, 60) is True
    assert a.allow("bucket", 2, 60) is False
    clock.advance(seconds=61)
    assert b.allow("bucket", 2, 60) is True


def test_ready_and_admin_metrics(db, clock) -> None:
    settings = Settings(admin_token="adm_test")
    app = create_app(db=db, clock=clock, settings=settings)
    with TestClient(app) as test_client:
        ready = test_client.get("/api/ready")
        assert ready.status_code == 200
        assert ready.json()["ready"] is True

        assert test_client.get("/api/metrics").status_code == 403
        assert test_client.get("/api/metrics", headers={"X-Munshi-Admin": "wrong"}).status_code == 403
        metrics = test_client.get("/api/metrics", headers={"X-Munshi-Admin": "adm_test"}).json()
        assert metrics["counters"]["families"] == 2
        assert metrics["audit_ok"] is True
        assert metrics["modes"]["payments_adapter"] == "persistent-ledger"


def test_request_id_header_and_env_config(client, monkeypatch) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "req_test123"})
    assert response.headers["X-Request-ID"] == "req_test123"
    generated = client.get("/api/health")
    assert generated.headers["X-Request-ID"].startswith("req_")

    monkeypatch.setenv("MUNSHI_MAX_TURNS", "7")
    monkeypatch.setenv("MUNSHI_ALLOW_DEMO_TOKENS", "false")
    loaded = Settings.from_env()
    assert loaded.max_turns_per_call == 7
    assert loaded.allow_demo_tokens is False


def test_concurrent_confirm_executes_once(db, clock, payments) -> None:
    orch = Orchestrator(db, clock=clock, payments=payments)
    call_id = orch.start_call("9812345678")["call_id"]
    orch.handle_turn(call_id, "bijli ka bill bharna hai")

    outcomes = []
    threads = [
        threading.Thread(target=lambda: outcomes.append(orch.handle_turn(call_id, "haan")))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    succeeded = db.transactions("fam_devi", states=[TxnState.SUCCEEDED])
    assert len(succeeded) == 1
    assert len(payments.charges) == 1
