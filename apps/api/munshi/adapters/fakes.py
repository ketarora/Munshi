"""Deterministic fakes. The entire product runs end-to-end with zero accounts."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field

from ..db import Database
from ..domain import ExecutionResult, Mode
from ..ports import Bill, BillNotFound, PaymentError


@dataclass
class MockLedger:
    """In-memory payment ledger with idempotency and failure injection."""

    name: str = "mock-ledger"
    mode: Mode = Mode.SIMULATED
    fail_next: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _seen: dict[str, ExecutionResult] = field(default_factory=dict, repr=False)
    charges: list[dict] = field(default_factory=list, repr=False)

    def charge(
        self,
        *,
        family_id: str,
        capability: str,
        payee: str,
        amount_paise: int,
        idempotency_key: str,
        description: str,
    ) -> ExecutionResult:
        with self._lock:
            if idempotency_key in self._seen:
                return self._seen[idempotency_key]
            if self.fail_next > 0:
                self.fail_next -= 1
                raise PaymentError("mock ledger declined the charge")
            reference = f"MOCK-{uuid.uuid4().hex[:10].upper()}"
            result = ExecutionResult(
                ok=True,
                reference=reference,
                message=f"{description} charged in mock ledger",
                mode=self.mode,
                raw={"amount_paise": amount_paise, "payee": payee, "family_id": family_id},
            )
            self._seen[idempotency_key] = result
            self.charges.append(
                {
                    "idempotency_key": idempotency_key,
                    "family_id": family_id,
                    "capability": capability,
                    "payee": payee,
                    "amount_paise": amount_paise,
                    "reference": reference,
                }
            )
            return result


@dataclass
class PersistentLedger:
    """SQLite-backed sandbox ledger. Idempotency survives process restarts."""

    db: Database
    name: str = "persistent-ledger"
    mode: Mode = Mode.SIMULATED
    fail_next: int = 0

    def charge(
        self,
        *,
        family_id: str,
        capability: str,
        payee: str,
        amount_paise: int,
        idempotency_key: str,
        description: str,
    ) -> ExecutionResult:
        existing = self.db.ledger_entry(idempotency_key)
        if existing:
            return ExecutionResult(
                ok=True,
                reference=existing["reference"],
                message=f"{description} charged in sandbox ledger (idempotent replay)",
                mode=self.mode,
                raw={"amount_paise": existing["amount_paise"], "payee": existing["payee"], "family_id": family_id},
            )
        if self.fail_next > 0:
            self.fail_next -= 1
            raise PaymentError("sandbox ledger declined the charge")
        reference = f"MNS-{uuid.uuid4().hex[:10].upper()}"
        row = self.db.record_ledger_entry(
            idempotency_key=idempotency_key,
            family_id=family_id,
            capability=capability,
            payee=payee,
            amount_paise=amount_paise,
            reference=reference,
        )
        return ExecutionResult(
            ok=True,
            reference=row["reference"],
            message=f"{description} charged in sandbox ledger",
            mode=self.mode,
            raw={"amount_paise": amount_paise, "payee": payee, "family_id": family_id},
        )


@dataclass
class FakeBiller:
    """SIMULATED biller backed by the local bills table and demo catalog."""

    db: Database
    name: str = "fake-biller"
    mode: Mode = Mode.SIMULATED

    def fetch_due(self, family_id: str, biller: str) -> Bill:
        row = self.db.bill(family_id, biller)
        if not row:
            raise BillNotFound(f"no unpaid {biller} bill for {family_id}")
        return Bill(
            biller=row["biller"],
            account_no=row["account_no"],
            amount_paise=row["amount_paise"],
            due_date=row["due_date"],
        )

    def list_due(self, family_id: str) -> list[Bill]:
        from datetime import timedelta

        from ..clock import iso
        from ..rupeepay import BILLER_CATALOG

        now = self.db.clock.now()
        due_date = (now + timedelta(days=7)).date().isoformat()
        custom = {
            fb["category"] for fb in self.db.list_family_billers(family_id, include_paid=True)
        }
        for account in self.db.list_bill_accounts(family_id):
            biller = account["biller"]
            if biller in custom:
                continue
            if self.db.bill_any(family_id, biller) is not None:
                continue
            price = BILLER_CATALOG.get(biller, {}).get("demo_paise")
            if price is None:
                continue
            self.db.upsert_bill(
                family_id=family_id,
                biller=biller,
                account_no=account["account_no"],
                amount_paise=price,
                due_date=due_date,
                source="demo_catalog",
                synced_at=iso(now),
                reset_paid=True,
            )
        return [
            Bill(
                biller=row["biller"],
                account_no=row["account_no"],
                amount_paise=row["amount_paise"],
                due_date=row["due_date"],
            )
            for row in self.db.list_bills(family_id)
            if row["biller"] not in custom
        ]

    def mark_paid(self, family_id: str, biller: str) -> None:
        row = self.db.bill(family_id, biller)
        if row:
            self.db.mark_bill_paid(row["id"])


@dataclass
class SimulatorNotifier:
    """Writes the child's voice-note inbox and parent callbacks into SQLite."""

    db: Database
    name: str = "simulator"

    def notify_child(
        self, *, family_id: str, kind: str, body: str, related_txn: str | None = None
    ) -> str:
        from ..clock import iso

        row = self.db.add_notification(
            family_id,
            "child_simulator",
            kind,
            body,
            iso(self.db.clock.now()),
            related_txn=related_txn,
        )
        return row["id"]

    def notify_callback(self, *, family_id: str, kind: str, body: str, related_txn: str | None = None) -> str:
        from ..clock import iso

        row = self.db.add_notification(
            family_id,
            "call_callback",
            kind,
            body,
            iso(self.db.clock.now()),
            related_txn=related_txn,
        )
        return row["id"]


@dataclass
class FlakyNotifier(SimulatorNotifier):
    """Notifier that fails on demand, for graceful-degradation tests."""

    fail: bool = False

    def notify_child(self, **kwargs) -> str:
        if self.fail:
            raise ConnectionError("notifier offline")
        return super().notify_child(**kwargs)
