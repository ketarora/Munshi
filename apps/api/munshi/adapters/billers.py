"""Biller adapters.

The default is ``FakeBiller`` (SIMULATED): it reads the local ``bills`` table.
``HttpBiller`` (LIVE) calls a configured biller gateway using the contract in
``docs/BILLER_CONTRACT.md``. It is enabled only when both ``MUNSHI_BILLER_URL``
and ``MUNSHI_BILLER_API_KEY`` are set. No vendor API shape is assumed here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.parse
import urllib.request
from typing import Any

from ..config import Settings
from ..domain import Mode
from ..ports import Bill, BillerUnavailable, BillNotFound


class HttpBiller:
    name = "http-biller"
    mode = Mode.LIVE

    def __init__(self, base_url: str, api_key: str, timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _signed_headers(self, family_id: str, extra: str = "") -> dict[str, str]:
        timestamp = str(int(time.time()))
        material = f"{timestamp}:{family_id}{extra}"
        signature = hmac.new(
            self.api_key.encode("utf-8"), material.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return {
            "X-Munshi-Key": self.api_key,
            "X-Munshi-Timestamp": timestamp,
            "X-Munshi-Signature": f"sha256={signature}",
            "accept": "application/json",
        }

    def list_due(self, family_id: str) -> list[Bill]:
        query = urllib.parse.urlencode({"family_id": family_id})
        request = urllib.request.Request(
            f"{self.base_url}/v1/bills?{query}",
            headers=self._signed_headers(family_id),
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise BillerUnavailable(f"biller gateway error: {type(exc).__name__}") from exc

        raw = payload.get("bills") if isinstance(payload, dict) else None
        if not isinstance(raw, list):
            raise BillerUnavailable("biller gateway returned malformed payload")

        bills: list[Bill] = []
        for item in raw:
            try:
                if not isinstance(item, dict):
                    raise ValueError("bill is not an object")
                biller = str(item["biller"]).strip().lower()
                account_no = str(item["account_no"]).strip()
                amount = item["amount_paise"]
                due_date = str(item["due_date"]).strip()
                if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
                    raise ValueError("amount_paise must be a non-negative integer")
                if not biller or not account_no or not due_date:
                    raise ValueError("missing bill fields")
            except (KeyError, TypeError, ValueError) as exc:
                raise BillerUnavailable("biller gateway returned malformed bill") from exc
            bills.append(
                Bill(biller=biller, account_no=account_no, amount_paise=amount, due_date=due_date)
            )
        return bills

    def fetch_due(self, family_id: str, biller: str) -> Bill:
        for bill in self.list_due(family_id):
            if bill.biller == biller:
                return bill
        raise BillNotFound(f"no unpaid {biller} bill for {family_id}")

    def mark_paid(self, family_id: str, biller: str) -> None:
        body = json.dumps({"family_id": family_id, "biller": biller}).encode("utf-8")
        headers = self._signed_headers(family_id, extra=f":{biller}")
        headers["content-type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}/v1/bills/paid", data=body, method="POST", headers=headers
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout):  # noqa: S310
                return
        except Exception as exc:
            raise BillerUnavailable(f"biller gateway error: {type(exc).__name__}") from exc


def build_biller(db: Any, settings: Settings) -> Any:
    """Pick the live gateway when configured, otherwise the deterministic fake."""
    from .fakes import FakeBiller

    if settings.biller_url and settings.biller_api_key:
        return HttpBiller(
            settings.biller_url, settings.biller_api_key, timeout=settings.biller_timeout_seconds
        )
    return FakeBiller(db)
