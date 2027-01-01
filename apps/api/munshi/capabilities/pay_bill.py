"""Bill payment.

The amount ALWAYS comes from the biller, never from speech, never from slots.
"""

from __future__ import annotations

from typing import Any

from ..domain import ExecutionResult, Mode, ResolvedAction
from ..money import speak_amount
from ..ports import BillNotFound
from .base import CapabilityContext

BILLER_LABELS = {"bijli": "Bijli", "paani": "Paani", "mobile": "Mobile"}


class PayBill:
    name = "pay_bill"
    requires_money = True
    supported_languages = ("hi", "hinglish", "en")
    slots_schema = {
        "type": "object",
        "required": ["biller"],
        "properties": {"biller": {"type": "string", "enum": ["bijli", "paani", "mobile"]}},
        "additionalProperties": False,
    }

    @property
    def mode(self) -> Mode:
        # Resolved per call from the payments adapter; default is honest.
        return Mode.SIMULATED

    def resolve(self, slots: dict[str, Any], ctx: CapabilityContext) -> ResolvedAction:
        family_biller_id = str(slots.get("family_biller_id") or "").strip()
        if family_biller_id:
            fb = ctx.db.family_biller(ctx.family_id, family_biller_id)
            if not fb or fb.get("paid"):
                raise BillNotFound("no unpaid bill for selected meter")
            return ResolvedAction(
                capability=self.name,
                description=f"{fb['nickname']} ({fb['biller_code']})",
                amount_paise=int(fb["amount_paise"]),
                payee=fb["category"],
                detail={
                    "family_biller_id": fb["id"],
                    "biller_code": fb["biller_code"],
                    "nickname": fb["nickname"],
                    "customer_params": fb["customer_params"],
                    "due_date": fb["due_date"],
                    "slots": {"biller": fb["category"], "family_biller_id": fb["id"]},
                },
            )
        biller = str(slots.get("biller") or "").strip().lower()
        if not biller:
            raise BillNotFound("no biller selected")
        # Saved family meters take over their category. Do not fall back to the
        # legacy demo bill after the saved meters are paid.
        if ctx.db.list_family_billers(ctx.family_id, category=biller, include_paid=True):
            raise BillNotFound(f"no unpaid {biller} meter for {ctx.family_id}")
        bill = ctx.biller.fetch_due(ctx.family_id, biller)
        row = ctx.db.bill(ctx.family_id, biller)
        return ResolvedAction(
            capability=self.name,
            description=f"{BILLER_LABELS.get(biller, biller)} bill",
            amount_paise=bill.amount_paise,
            payee=biller,
            detail={
                "account_no": bill.account_no,
                "due_date": bill.due_date,
                "bill_id": row["id"] if row else None,
                "slots": {"biller": biller},
            },
        )

    def execute(
        self, resolved: ResolvedAction, *, ctx: CapabilityContext, idempotency_key: str
    ) -> ExecutionResult:
        assert resolved.amount_paise is not None and resolved.payee is not None
        result = ctx.payments.charge(
            family_id=ctx.family_id,
            capability=self.name,
            payee=resolved.payee,
            amount_paise=resolved.amount_paise,
            idempotency_key=idempotency_key,
            description=resolved.description,
        )
        if result.ok:
            family_biller_id = resolved.detail.get("family_biller_id")
            if family_biller_id:
                ctx.db.mark_family_biller_paid(ctx.family_id, str(family_biller_id))
                return result
            try:
                ctx.biller.mark_paid(ctx.family_id, resolved.payee)
            except Exception:
                # The charge already settled. A biller sync failure must not turn it into FAILED.
                ctx.db.audit(
                    "biller", "bill.mark_paid_failed",
                    {"family_id": ctx.family_id, "biller": resolved.payee},
                )
        return result

    def describe_for_speech(self, resolved: ResolvedAction, lang: str = "hi") -> str:
        amount = speak_amount(resolved.amount_paise or 0, lang)
        nickname = resolved.detail.get("nickname")
        label = nickname or BILLER_LABELS.get(resolved.payee or "", resolved.description)
        if lang.startswith("en"):
            return f"{label} bill, {amount}. Shall I pay it?"
        return f"{label} ka bill, {amount}. Bhar doon?"
