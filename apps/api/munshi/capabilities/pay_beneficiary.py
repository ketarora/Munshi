"""Saved family beneficiary transfer capability.

Only executes for allowlisted beneficiaries pre-registered by the child with
explicit per-transaction and daily caps. Unregistered payees remain blocked by
``unsupported_transfer``.
"""

from __future__ import annotations

from typing import Any

from ..domain import ExecutionResult, Mode, ResolvedAction
from ..errors import InvalidInput
from ..money import rupees_to_paise, speak_amount
from .base import CapabilityContext


class PayBeneficiary:
    name = "pay_beneficiary"
    requires_money = True
    supported_languages = ("hi", "hinglish", "en")
    slots_schema = {
        "type": "object",
        "required": ["beneficiary_id", "amount_rupees"],
        "properties": {
            "beneficiary_id": {"type": "string"},
            "amount_rupees": {"type": "integer", "minimum": 1},
        },
        "additionalProperties": False,
    }

    @property
    def mode(self) -> Mode:
        return Mode.SIMULATED

    def resolve(self, slots: dict[str, Any], ctx: CapabilityContext) -> ResolvedAction:
        ben_id = str(slots.get("beneficiary_id") or "").strip()
        ben = ctx.db.beneficiary(ctx.family_id, ben_id)
        if not ben:
            raise InvalidInput("Beneficiary not found")
        amount_rupees = slots.get("amount_rupees")
        if amount_rupees is None or int(amount_rupees) <= 0:
            raise InvalidInput("Amount missing")
        amount_paise = rupees_to_paise(int(amount_rupees))
        display = f"{ben['name']} ({ben['label']})" if ben.get("label") else ben["name"]
        return ResolvedAction(
            capability=self.name,
            description=f"{display} ko transfer",
            amount_paise=amount_paise,
            payee=ben["id"],
            detail={
                "beneficiary_id": ben["id"],
                "beneficiary_name": ben["name"],
                "beneficiary_label": ben["label"],
                "upi_id": ben["upi_id"],
                "beneficiary_per_txn_cap": int(ben["per_txn_cap"]),
                "beneficiary_daily_cap": int(ben["daily_cap"]),
                "slots": {"beneficiary_id": ben["id"], "amount_rupees": int(amount_rupees)},
            },
        )

    def execute(
        self, resolved: ResolvedAction, *, ctx: CapabilityContext, idempotency_key: str
    ) -> ExecutionResult:
        assert resolved.amount_paise is not None and resolved.payee is not None
        return ctx.payments.charge(
            family_id=ctx.family_id,
            capability=self.name,
            payee=resolved.payee,
            amount_paise=resolved.amount_paise,
            idempotency_key=idempotency_key,
            description=resolved.description,
        )

    def describe_for_speech(self, resolved: ResolvedAction, lang: str = "hi") -> str:
        amount = speak_amount(resolved.amount_paise or 0, lang)
        name = resolved.detail.get("beneficiary_name", "beneficiary")
        label = resolved.detail.get("beneficiary_label", "")
        who = f"{name} ({label})" if label else name
        if lang.startswith("en"):
            return f"Send {amount} to {who}. Shall I pay?"
        return f"{who} ko {amount} bhej doon?"

