"""Bill fetching flow: sync, account linking, live gateway adapter, fail-closed."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fastapi.testclient import TestClient

from munshi.adapters.billers import HttpBiller
from munshi.config import Settings
from munshi.domain import Mode
from munshi.orchestrator import Orchestrator
from munshi.ports import Bill, BillerUnavailable
from munshi.service import create_app

from conftest import CHILD_TOKEN, OTHER_CHILD_TOKEN, auth, start_parent_call


class _Gateway:
    """Tiny local HTTP server that stands in for a biller gateway."""

    def __init__(self, bills: list[dict], fail: bool = False) -> None:
        self.bills = bills
        self.fail = fail
        self.requests: list[dict] = []
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                gateway.requests.append({"path": self.path, "headers": dict(self.headers)})
                if gateway.fail:
                    self.send_response(500)
                    self.end_headers()
                    return
                body = json.dumps({"bills": gateway.bills}).encode("utf-8")
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("content-length", "0"))
                raw = self.rfile.read(length)
                gateway.requests.append(
                    {"path": self.path, "headers": dict(self.headers), "body": raw}
                )
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args) -> None:  # noqa: D401
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self) -> "_Gateway":
        self.thread.start()
        return self

    def __exit__(self, *args) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_bill_sync_returns_due_bills_and_audits(client) -> None:
    result = client.post("/api/console/bills/sync", headers=auth())
    assert result.status_code == 200
    body = result.json()
    assert body["synced"] == 2
    assert body["mode"] == "SIMULATED"
    assert {bill["biller"] for bill in body["bills"]} == {"bijli", "paani"}

    listing = client.get("/api/console/bills", headers=auth()).json()
    assert listing["modes"]["biller"] == "fake-biller"
    assert listing["modes"]["biller_mode"] == "SIMULATED"
    assert listing["history"] == []

    events = [row["event"] for row in client.get("/api/audit", headers=auth()).json()["rows"]]
    assert "bills.synced" in events


def test_link_account_creates_demo_bill_and_parent_can_pay_it(client) -> None:
    linked = client.post(
        "/api/console/bills/link",
        json={"biller": "mobile", "account_no": "98765-43210"},
        headers=auth(),
    )
    assert linked.status_code == 200
    body = linked.json()
    assert body["linked"]["biller"] == "mobile"
    mobile = next(bill for bill in body["bills"] if bill["biller"] == "mobile")
    assert mobile["amount_paise"] == 29900
    assert mobile["source"] == "demo_catalog"

    start = client.post("/api/calls/start", json={"caller_number": "9812345678"}).json()
    call_id = start["call_id"]
    readback = client.post(
        f"/api/calls/{call_id}/turn", json={"text": "mobile ka bill bhar do"}
    ).json()
    # mobile is not on the Devi allowlist, so the child must approve it.
    assert readback["decision"] == "REQUIRE_CHILD_APPROVAL"
    assert readback["txn"]["amount_paise"] == 29900
    approval_id = readback["approval"]["id"]

    paid = client.post(
        f"/api/console/approvals/{approval_id}", json={"decision": "approve"}, headers=auth()
    ).json()
    assert paid["status"] == "approved"
    assert paid["txn"]["state"] == "SUCCEEDED"

    listing = client.get("/api/console/bills", headers=auth()).json()
    assert all(bill["biller"] != "mobile" for bill in listing["bills"])
    assert any(bill["biller"] == "mobile" for bill in listing["history"])
    assert any(account["biller"] == "mobile" for account in listing["accounts"])


def test_link_rejects_unknown_biller_and_bad_account(client) -> None:
    bad_biller = client.post(
        "/api/console/bills/link",
        json={"biller": "crypto", "account_no": "ABC123"},
        headers=auth(),
    )
    assert bad_biller.status_code == 422
    bad_account = client.post(
        "/api/console/bills/link",
        json={"biller": "bijli", "account_no": "!"},
        headers=auth(),
    )
    assert bad_account.status_code == 422


def test_bills_are_tenant_scoped(client) -> None:
    devi = client.get("/api/console/bills", headers=auth(CHILD_TOKEN)).json()
    sharma = client.get("/api/console/bills", headers=auth(OTHER_CHILD_TOKEN)).json()
    assert {bill["biller"] for bill in devi["bills"]} == {"bijli", "paani"}
    assert {bill["biller"] for bill in sharma["bills"]} == {"bijli"}
    assert sharma["bills"][0]["amount_paise"] == 98000

    client.post(
        "/api/console/bills/link",
        json={"biller": "mobile", "account_no": "SHARMA-001"},
        headers=auth(OTHER_CHILD_TOKEN),
    )
    devi_after = client.get("/api/console/bills", headers=auth(CHILD_TOKEN)).json()
    assert all(bill["biller"] != "mobile" for bill in devi_after["bills"])


def test_http_biller_syncs_from_gateway_with_signature(db, clock) -> None:
    gateway_bills = [
        {"biller": "bijli", "account_no": "BRPL-7777", "amount_paise": 135000, "due_date": "2026-12-25"},
        {"biller": "paani", "account_no": "DJB-8888", "amount_paise": 80000, "due_date": "2026-12-28"},
    ]
    with _Gateway(gateway_bills) as gateway:
        settings = Settings(biller_url=gateway.url, biller_api_key="test-key")
        app = create_app(db=db, clock=clock, settings=settings)
        with TestClient(app) as test_client:
            health = test_client.get("/api/health").json()
            assert health["biller"] == "http-biller"
            assert health["biller_mode"] == "LIVE"

            synced = test_client.post("/api/console/bills/sync", headers=auth())
            assert synced.status_code == 200
            body = synced.json()
            assert body["mode"] == "LIVE"
            assert body["synced"] == 2
            bijli = next(bill for bill in body["bills"] if bill["biller"] == "bijli")
            assert bijli["amount_paise"] == 135000
            assert bijli["source"] == "biller"

            request = gateway.requests[0]
            assert request["path"].startswith("/v1/bills?family_id=fam_devi")
            assert request["headers"]["X-Munshi-Key"] == "test-key"
            timestamp = request["headers"]["X-Munshi-Timestamp"]
            expected = hmac.new(
                b"test-key", f"{timestamp}:fam_devi".encode("utf-8"), hashlib.sha256
            ).hexdigest()
            assert request["headers"]["X-Munshi-Signature"] == f"sha256={expected}"

            # The parent call now reads the live gateway amount.
            start = test_client.post(
                "/api/calls/start", json={"caller_number": "9812345678"}
            ).json()
            turn = test_client.post(
                f"/api/calls/{start['call_id']}/turn",
                json={"text": "bijli ka bill bharna hai"},
            ).json()
            assert turn["trace"]["resolved"]["amount_paise"] == 135000


def test_http_biller_failure_degrades_honestly(db, clock) -> None:
    with _Gateway([], fail=True) as gateway:
        settings = Settings(biller_url=gateway.url, biller_api_key="test-key")
        app = create_app(db=db, clock=clock, settings=settings)
        with TestClient(app) as test_client:
            sync = test_client.post("/api/console/bills/sync", headers=auth())
            assert sync.status_code == 503

            start = test_client.post(
                "/api/calls/start", json={"caller_number": "9812345678"}
            ).json()
            turn = test_client.post(
                f"/api/calls/{start['call_id']}/turn",
                json={"text": "bijli ka bill bharna hai"},
            ).json()
            assert turn["decision"] == "REJECT"
            assert turn["txn"] is None
            assert turn["trace"]["degraded"] is True
            assert "biller se baat nahi" in turn["reply"].lower()


def test_http_biller_rejects_malformed_payload() -> None:
    with _Gateway([{"biller": "bijli", "account_no": "X", "amount_paise": "lots", "due_date": "2026-12-25"}]) as gateway:
        biller = HttpBiller(gateway.url, "test-key")
        try:
            biller.list_due("fam_devi")
            raise AssertionError("expected BillerUnavailable")
        except BillerUnavailable:
            pass


class _FlakyBiller:
    name = "flaky-biller"
    mode = Mode.SIMULATED

    def __init__(self) -> None:
        self.calls = 0

    def fetch_due(self, family_id: str, biller: str) -> Bill:
        self.calls += 1
        if self.calls > 1:
            raise BillerUnavailable("gateway down")
        return Bill(biller=biller, account_no="BRPL-4471", amount_paise=124000, due_date="2026-11-27")

    def list_due(self, family_id: str) -> list[Bill]:
        return []

    def mark_paid(self, family_id: str, biller: str) -> None:
        return


def test_fail_closed_when_biller_unavailable_at_confirmation(db, clock, payments) -> None:
    biller = _FlakyBiller()
    orch = Orchestrator(db, clock=clock, payments=payments, biller=biller)
    call_id = start_parent_call(orch)
    first = orch.handle_turn(call_id, "bijli ka bill bharna hai")
    assert first.txn is not None and first.txn["state"] == "AWAITING_READBACK"

    outcome = orch.handle_turn(call_id, "haan")
    assert outcome.decision == "REJECT"
    assert outcome.txn is not None and outcome.txn["state"] == "CANCELLED"
    assert outcome.txn["reason"] == "revalidation_failed"
    assert "Kuch nahi kata" in outcome.reply
    assert payments.charges == []


def test_fail_closed_when_biller_unavailable_at_approval(db, clock, payments) -> None:
    biller = _FlakyBiller()
    orch = Orchestrator(db, clock=clock, payments=payments, biller=biller)
    call_id = start_parent_call(orch)
    first = orch.handle_turn(call_id, "paani ka bill bharna hai")
    assert first.approval is not None
    approval_id = first.approval["id"]

    result = orch.decide_approval(approval_id, "approve", family_id="fam_devi")
    assert result["status"] == "revalidation_failed"
    assert result["txn"]["state"] == "CANCELLED"
    assert payments.charges == []


def test_legacy_database_is_migrated_on_open(tmp_path) -> None:
    import sqlite3

    from munshi.db import Database

    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE audit_log (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            actor TEXT NOT NULL,
            event TEXT NOT NULL,
            payload TEXT NOT NULL,
            prev_hash TEXT NOT NULL,
            hash TEXT NOT NULL
        );
        CREATE TABLE bills (
            id TEXT PRIMARY KEY,
            family_id TEXT NOT NULL,
            biller TEXT NOT NULL,
            account_no TEXT NOT NULL,
            amount_paise INTEGER NOT NULL,
            due_date TEXT NOT NULL,
            paid INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    conn.close()

    db = Database(str(path))
    audit_columns = {row["name"] for row in db.conn.execute("PRAGMA table_info(audit_log)")}
    bill_columns = {row["name"] for row in db.conn.execute("PRAGMA table_info(bills)")}
    assert "family_id" in audit_columns
    assert {"source", "synced_at", "updated_at"} <= bill_columns
    db.seed_demo()
    db.audit("system", "migration.check", {"family_id": "fam_devi"})
    assert db.verify_audit().ok is True
    db.close()
