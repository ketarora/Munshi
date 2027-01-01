"""FastAPI surface: call gateway, family console, judge trace, webhooks, auth."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from typing import Any

from fastapi import Body, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .adapters.fakes import PersistentLedger
from .clock import Clock, SystemClock, iso
from .config import Settings
from .db import Database
from .domain import TxnState
from .errors import MunshiError
from .orchestrator import Orchestrator
from .privacy import hash_phone, mask_phone, normalise_phone
from .rupeepay import BBPS_BILLER_CATALOG

logger = logging.getLogger("munshi.api")


class StartCallIn(BaseModel):
    caller_number: str | None = Field(default=None, max_length=20)


class TurnIn(BaseModel):
    text: str | None = Field(default=None, max_length=1000)
    confidence: float = Field(default=0.9, ge=0, le=1)
    silence: bool = False
    interrupt: bool = False


class DtmfIn(BaseModel):
    key: str = Field(min_length=1, max_length=2)


class ApprovalIn(BaseModel):
    decision: str = Field(pattern="^(approve|deny)$")


class VoiceIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class PauseIn(BaseModel):
    paused: bool


class LimitsIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ConfirmLimitsIn(BaseModel):
    token: str = Field(min_length=4, max_length=80)
    confirmed: bool = True
    second_factor: str | None = Field(default=None, max_length=20)


class LoginIn(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    otp: str = Field(min_length=4, max_length=12)


class BillLinkIn(BaseModel):
    biller: str = Field(min_length=1, max_length=20)
    account_no: str = Field(min_length=3, max_length=24)


class FamilyBillerIn(BaseModel):
    biller_code: str = Field(min_length=2, max_length=32)
    nickname: str = Field(min_length=1, max_length=80)
    customer_params: dict[str, str] = Field(default_factory=dict)
    amount_rupees: int | None = Field(default=None, ge=1, le=100000)


class BeneficiaryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=80)
    upi_id: str = Field(min_length=5, max_length=80)
    per_txn_cap_rupees: int = Field(ge=1, le=50000)
    daily_cap_rupees: int = Field(ge=1, le=100000)


class OnboardIn(BaseModel):
    family_name: str = Field(min_length=1, max_length=80)
    parent_name: str = Field(min_length=1, max_length=80)
    parent_phone: str = Field(min_length=10, max_length=20)
    child_name: str = Field(min_length=1, max_length=80)
    child_phone: str = Field(min_length=10, max_length=20)
    monthly_rupees: int = Field(default=5000, ge=100, le=1000000)
    per_txn_rupees: int = Field(default=2000, ge=100, le=1000000)


def _verify_signature(secret: str, body: bytes, signature: str | None) -> bool:
    if not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.removeprefix("sha256="))


def create_app(
    *,
    db: Database | None = None,
    clock: Clock | None = None,
    settings: Settings | None = None,
    orchestrator: Orchestrator | None = None,
) -> FastAPI:
    clock = clock or SystemClock()
    settings = settings or Settings.from_env()
    db = db or Database(settings.db_path or ":memory:", clock=clock)
    orchestrator = orchestrator or Orchestrator(
        db, clock=clock, settings=settings, payments=PersistentLedger(db)
    )
    started_at = time.monotonic()

    app = FastAPI(title="Munshi API", version="0.2.0")
    app.state.db = db
    app.state.clock = clock
    app.state.settings = settings
    app.state.orchestrator = orchestrator

    extra_origins = [
        o.strip() for o in os.getenv("MUNSHI_CORS_ORIGINS", "").split(",") if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "https://munshi-gules.vercel.app",
            *extra_origins,
        ],
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$|^https://[a-zA-Z0-9-]+\.vercel\.app$",
        allow_methods=["*"],
        allow_headers=["*"],
        allow_private_network=True,
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or f"req_{uuid.uuid4().hex[:12]}"
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        if request.url.path.startswith("/api/"):
            logger.info(
                json.dumps(
                    {
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": response.status_code,
                        "ms": elapsed_ms,
                    }
                )
            )
        return response

    @app.exception_handler(MunshiError)
    async def munshi_error(_: Request, exc: MunshiError) -> Any:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": type(exc).__name__, "detail": str(exc)},
        )

    def resolve_token(token: str | None) -> tuple[dict[str, Any], dict[str, Any] | None] | None:
        """Return (family, session_or_None) for a valid session or demo token."""
        if not token:
            return None
        session = db.session(token)
        if session:
            family = db.family(session["family_id"])
            if family:
                return family, session
        if settings.allow_demo_tokens:
            family = db.family_by_token(token)
            if family:
                return family, None
        return None

    def family_or_401(token: str | None) -> dict[str, Any]:
        resolved = resolve_token(token)
        if resolved is None:
            if not token:
                raise HTTPException(status_code=401, detail="Missing X-Munshi-Token")
            raise HTTPException(status_code=401, detail="Unknown or expired console token")
        return resolved[0]

    def require_admin(x_munshi_admin: str | None) -> None:
        if not settings.admin_token or not x_munshi_admin:
            raise HTTPException(status_code=403, detail="Admin token required")
        if not hmac.compare_digest(settings.admin_token, x_munshi_admin):
            raise HTTPException(status_code=403, detail="Admin token required")

    # ------------------------------------------------------------------ system
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "service": "munshi-api",
            "version": "0.2.0",
            "payments_adapter": orchestrator.payments.name,
            "payments_mode": orchestrator.payments.mode.value,
            "biller": orchestrator.biller.name,
            "biller_mode": orchestrator.biller.mode.value,
            "understanding": getattr(orchestrator.understanding, "name", "rule-based"),
            "audit_ok": db.verify_audit().ok,
        }

    @app.get("/api/ready")
    def ready() -> JSONResponse:
        try:
            db.conn.execute("SELECT 1").fetchone()
            audit = db.verify_audit()
            ok = audit.ok
            payload: dict[str, Any] = {
                "ready": ok,
                "database": "ok",
                "audit_ok": audit.ok,
                "audit_entries": audit.entries,
            }
        except Exception as exc:  # pragma: no cover - defensive
            ok = False
            payload = {"ready": False, "database": "error", "detail": type(exc).__name__}
        return JSONResponse(status_code=200 if ok else 503, content=payload)

    @app.get("/api/metrics")
    def metrics(x_munshi_admin: str | None = Header(default=None)) -> dict[str, Any]:
        require_admin(x_munshi_admin)
        audit = db.verify_audit()
        return {
            "environment": settings.environment,
            "uptime_seconds": round(time.monotonic() - started_at, 2),
            "audit_ok": audit.ok,
            "counters": db.metrics(),
            "modes": {
                "understanding": getattr(orchestrator.understanding, "name", "rule-based"),
                "payments": orchestrator.payments.mode.value,
                "payments_adapter": orchestrator.payments.name,
                "biller": orchestrator.biller.name,
                "notifier": orchestrator.notifier.name,
                "demo_tokens_allowed": settings.allow_demo_tokens,
            },
        }

    # -------------------------------------------------------------------- auth
    @app.post("/api/auth/login")
    def login(payload: LoginIn) -> dict[str, Any]:
        digits = normalise_phone(payload.phone)
        phone_hash = hash_phone(digits)
        if not db.rate_hit(
            f"login:{phone_hash}",
            settings.login_attempt_limit,
            settings.login_attempt_window_seconds,
        ):
            raise HTTPException(status_code=429, detail="Bahut baar galat koshish. Thodi der baad try karein.")
        user = db.user_by_phone_hash(phone_hash)
        otp_ok = hmac.compare_digest(payload.otp.strip(), settings.login_otp)
        if not user or user["role"] != "child" or not otp_ok:
            db.audit("auth", "login.failed", {"caller_ref": phone_hash})
            raise HTTPException(status_code=401, detail="Phone ya code galat hai.")
        family = db.family(user["family_id"])
        if not family:
            raise HTTPException(status_code=401, detail="Family not found.")
        session = db.create_session(
            family_id=family["id"],
            user_id=user["id"],
            role="child",
            ttl_seconds=settings.session_ttl_seconds,
        )
        db.audit(
            "auth", "session.created",
            {"family_id": family["id"], "user_id": user["id"], "role": "child"},
        )
        return {
            "token": session["token"],
            "expires_at": session["expires_at"],
            "family": {"id": family["id"], "name": family["name"]},
            "user": {"id": user["id"], "name": user["display_name"], "role": "child"},
        }

    @app.post("/api/auth/logout")
    def logout(x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        resolved = resolve_token(x_munshi_token)
        if resolved is None:
            raise HTTPException(status_code=401, detail="Unknown or expired console token")
        family, session = resolved
        if session and x_munshi_token:
            db.revoke_session(x_munshi_token)
        db.audit("auth", "session.revoked", {"family_id": family["id"]})
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        resolved = resolve_token(x_munshi_token)
        if resolved is None:
            raise HTTPException(status_code=401, detail="Unknown or expired console token")
        family, session = resolved
        user = db.users(family["id"])
        child = next((u for u in user if u["role"] == "child"), None)
        return {
            "family": {"id": family["id"], "name": family["name"]},
            "user": {
                "id": session["user_id"] if session else (child["id"] if child else None),
                "name": child["display_name"] if child else "",
                "role": "child",
            },
            "auth_mode": "session" if session else "demo_token",
            "expires_at": session["expires_at"] if session else None,
        }

    # -------------------------------------------------------------- onboarding
    @app.post("/api/onboarding/family")
    def onboard_family(payload: OnboardIn) -> dict[str, Any]:
        parent_digits = normalise_phone(payload.parent_phone)
        child_digits = normalise_phone(payload.child_phone)
        if len(parent_digits) != 10 or len(child_digits) != 10:
            raise HTTPException(status_code=422, detail="Phone number 10 digits ka hona chahiye.")
        if parent_digits == child_digits:
            raise HTTPException(status_code=422, detail="Parent aur child ke number alag hone chahiye.")
        parent_hash = hash_phone(parent_digits)
        child_hash = hash_phone(child_digits)
        if db.user_by_phone_hash(parent_hash) or db.user_by_phone_hash(child_hash):
            raise HTTPException(status_code=409, detail="Ye number pehle se registered hai.")
        if payload.per_txn_rupees > payload.monthly_rupees:
            raise HTTPException(status_code=422, detail="Per-transaction limit monthly limit se zyada nahi ho sakti.")
        monthly = payload.monthly_rupees * 100
        per_txn = payload.per_txn_rupees * 100
        daily = min(monthly, per_txn * 2)
        family_id = f"fam_{uuid.uuid4().hex[:8]}"
        parent_id = f"usr_{uuid.uuid4().hex[:8]}"
        child_id = f"usr_{uuid.uuid4().hex[:8]}"
        family = db.create_family(
            family_id=family_id,
            name=payload.family_name.strip(),
            child_token=f"cht_{uuid.uuid4().hex}",
            timezone=settings.monthly_timezone,
            parent_id=parent_id,
            parent_name=payload.parent_name.strip(),
            parent_phone_hash=parent_hash,
            child_id=child_id,
            child_name=payload.child_name.strip(),
            child_phone_hash=child_hash,
            per_txn_cap=per_txn,
            daily_cap=daily,
            monthly_cap=monthly,
            hard_ceiling=monthly,
            capabilities_enabled=["pay_bill", "book_gas_cylinder", "refill_medicine", "message_child"],
            allowlisted_payees=["bijli", "gas", "dawai"],
        )
        session = db.create_session(
            family_id=family["id"], user_id=child_id, role="child",
            ttl_seconds=settings.session_ttl_seconds,
        )
        db.audit(
            "onboarding", "family.created",
            {"family_id": family["id"], "monthly_cap": monthly, "per_txn_cap": per_txn},
        )
        return {
            "family_id": family["id"],
            "family_name": family["name"],
            "parent": {"name": payload.parent_name.strip(), "masked": mask_phone(parent_digits)},
            "child": {"name": payload.child_name.strip(), "masked": mask_phone(child_digits)},
            "token": session["token"],
            "expires_at": session["expires_at"],
            "limits": {
                "per_txn_cap_paise": per_txn,
                "daily_cap_paise": daily,
                "monthly_cap_paise": monthly,
                "hard_ceiling_paise": monthly,
            },
        }

    # ------------------------------------------------------------------- calls
    @app.post("/api/calls/start")
    def start_call(payload: StartCallIn) -> dict[str, Any]:
        return orchestrator.start_call(payload.caller_number)

    @app.post("/api/calls/{call_id}/turn")
    def turn(call_id: str, payload: TurnIn) -> dict[str, Any]:
        outcome = orchestrator.handle_turn(
            call_id, payload.text, asr_confidence=payload.confidence,
            silence=payload.silence, interrupt=payload.interrupt,
        )
        return {
            "call_id": call_id,
            "reply": outcome.reply,
            "lang": outcome.lang,
            "decision": outcome.decision,
            "trace": outcome.trace,
            "txn": orchestrator._txn_public(outcome.txn) if outcome.txn else None,
            "approval": outcome.approval,
            "done": outcome.done,
        }

    @app.post("/api/calls/{call_id}/dtmf")
    def dtmf(call_id: str, payload: DtmfIn) -> dict[str, Any]:
        call = db.call(call_id)
        if call and call["meta"].get("awaiting") == "disambiguation" and payload.key in {"1", "2", "3", "4", "5"}:
            text: str | None = payload.key
        else:
            mapping = {"1": "haan", "2": "nahi", "*": "phir bolo"}
            text = mapping.get(payload.key)
        if text is None:
            raise HTTPException(status_code=422, detail="Unsupported key")
        outcome = orchestrator.handle_turn(call_id, text)
        return {
            "call_id": call_id, "reply": outcome.reply, "lang": outcome.lang,
            "decision": outcome.decision, "trace": outcome.trace,
            "txn": orchestrator._txn_public(outcome.txn) if outcome.txn else None,
            "approval": outcome.approval, "done": outcome.done,
        }

    @app.post("/api/calls/{call_id}/end")
    def end_call(call_id: str) -> dict[str, Any]:
        return orchestrator.end_call(call_id)

    # ----------------------------------------------------------------- console
    @app.get("/api/console/bootstrap")
    def bootstrap(request: Request, x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        snapshot = orchestrator.console_snapshot(family["id"])
        snapshot["modes"]["asr"] = "browser-live"
        snapshot["modes"]["tts"] = "browser-live"
        resolved = resolve_token(x_munshi_token)
        snapshot["auth_mode"] = "session" if resolved and resolved[1] else "demo_token"
        return snapshot

    @app.post("/api/console/approvals/{approval_id}")
    def decide(
        approval_id: str, payload: ApprovalIn,
        x_munshi_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        result = orchestrator.decide_approval(
            approval_id, payload.decision, family_id=family["id"], by="child", channel="console",
        )
        result["txn"] = orchestrator._txn_public(result["txn"]) if result.get("txn") else None
        return result

    @app.post("/api/console/approvals/{approval_id}/voice")
    def decide_voice(
        approval_id: str, payload: VoiceIn,
        x_munshi_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        proposal = orchestrator.understanding.understand(payload.text, context={"channel": "child"})
        if proposal.intent == "affirm":
            decision = "approve"
        elif proposal.intent in {"deny", "pause"}:
            decision = "deny"
        else:
            raise HTTPException(status_code=422, detail="Samajh nahi aaya: haan ya na boliye")
        result = orchestrator.decide_approval(
            approval_id, decision, family_id=family["id"], by="child", channel="voice",
        )
        result["txn"] = orchestrator._txn_public(result["txn"]) if result.get("txn") else None
        return result

    @app.post("/api/console/pause")
    def pause(payload: PauseIn, x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        return orchestrator.set_paused(family["id"], payload.paused)

    @app.post("/api/console/pause/voice")
    def pause_voice(payload: VoiceIn, x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        return orchestrator.child_voice_command(family["id"], payload.text)

    @app.post("/api/console/limits/parse")
    def limits_parse(payload: LimitsIn, x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        return orchestrator.parse_limits(family["id"], payload.text)

    @app.post("/api/console/limits/confirm")
    def limits_confirm(payload: ConfirmLimitsIn, x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        return orchestrator.confirm_limits(
            family["id"], payload.token, confirmed=payload.confirmed, second_factor=payload.second_factor,
        )

    @app.get("/api/console/bills")
    def bills(x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        return {
            "bills": db.list_bills(family["id"]),
            "history": db.list_bill_history(family["id"], limit=10),
            "accounts": db.list_bill_accounts(family["id"]),
            "modes": {
                "biller": orchestrator.biller.name,
                "biller_mode": orchestrator.biller.mode.value,
            },
        }

    @app.post("/api/console/bills/sync")
    def bills_sync(x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        return orchestrator.sync_bills(family["id"])

    @app.post("/api/console/bills/link")
    def bills_link(
        payload: BillLinkIn, x_munshi_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        return orchestrator.link_bill_account(family["id"], payload.biller, payload.account_no)

    @app.get("/api/billers/catalog")
    def billers_catalog() -> dict[str, Any]:
        return {"catalog": list(BBPS_BILLER_CATALOG.values())}

    @app.post("/api/console/billers")
    def add_family_biller(
        payload: FamilyBillerIn, x_munshi_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        biller = orchestrator.add_family_biller(
            family["id"],
            biller_code=payload.biller_code,
            nickname=payload.nickname,
            customer_params=payload.customer_params,
            amount_rupees=payload.amount_rupees,
        )
        return {"biller": biller}

    @app.delete("/api/console/billers/{biller_id}")
    def delete_family_biller(
        biller_id: str, x_munshi_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        removed = db.delete_family_biller(family["id"], biller_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Biller not found")
        return {"deleted": True, "id": biller_id}

    @app.post("/api/console/beneficiaries")
    def add_beneficiary(
        payload: BeneficiaryIn, x_munshi_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        ben = orchestrator.add_family_beneficiary(
            family["id"],
            name=payload.name,
            label=payload.label,
            upi_id=payload.upi_id,
            per_txn_cap_rupees=payload.per_txn_cap_rupees,
            daily_cap_rupees=payload.daily_cap_rupees,
        )
        return {"beneficiary": ben}

    @app.delete("/api/console/beneficiaries/{beneficiary_id}")
    def delete_beneficiary(
        beneficiary_id: str, x_munshi_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        removed = db.delete_beneficiary(family["id"], beneficiary_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Beneficiary not found")
        return {"deleted": True, "id": beneficiary_id}

    @app.get("/api/calls")
    def list_calls(x_munshi_token: str | None = Header(default=None), limit: int = 12) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        calls = db.list_calls(family["id"], limit=max(1, min(limit, 50)))
        for call in calls:
            call["turns"] = db.turns(call["id"])
        return {"calls": calls}

    @app.get("/api/calls/{call_id}/trace")
    def trace(call_id: str, x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        call = db.call(call_id)
        if not call or call["family_id"] != family["id"]:
            raise HTTPException(status_code=404, detail="Call not found")
        audit = db.verify_audit()
        return {
            "call": call,
            "turns": db.turns(call_id),
            "audit": {"ok": audit.ok, "entries": audit.entries, "first_bad_seq": audit.first_bad_seq},
            "audit_rows": db.audit_rows(family_id=family["id"])[-40:],
        }

    @app.get("/api/audit")
    def audit(x_munshi_token: str | None = Header(default=None)) -> dict[str, Any]:
        family = family_or_401(x_munshi_token)
        status = db.verify_audit()
        return {
            "ok": status.ok, "entries": status.entries, "first_bad_seq": status.first_bad_seq,
            "rows": db.audit_rows(family_id=family["id"])[-80:],
        }

    @app.post("/api/webhooks/payments")
    async def payments_webhook(
        request: Request,
        x_munshi_signature: str | None = Header(default=None),
    ) -> dict[str, Any]:
        raw = await request.body()
        if not _verify_signature(settings.webhook_secret, raw, x_munshi_signature):
            raise HTTPException(status_code=401, detail="Invalid signature")
        try:
            payload = json.loads(raw.decode("utf-8"))
            event_id = str(payload["event_id"])
            txn_id = str(payload.get("txn_id", ""))
            event = str(payload.get("event", ""))
        except (ValueError, KeyError, TypeError):
            raise HTTPException(status_code=422, detail="Malformed webhook payload") from None

        fresh = db.record_webhook_event(event_id, iso(clock.now()))
        db.audit("webhook", "webhook.received", {"event_id": event_id, "event": event, "fresh": fresh})
        if not fresh:
            return {"status": "duplicate", "event_id": event_id}

        txn = db.transaction(txn_id) if txn_id else None
        if txn and event == "payment.settled" and txn["state"] == TxnState.EXECUTING.value:
            db.set_transaction_state(txn_id, TxnState.SUCCEEDED, reason="webhook_settled")
        return {"status": "accepted", "event_id": event_id}

    @app.post("/api/demo/reset")
    def demo_reset(x_munshi_admin: str | None = Header(default=None)) -> dict[str, Any]:
        if settings.environment not in {"demo", "test", "development", "dev"}:
            require_admin(x_munshi_admin)
        started = time.perf_counter()
        db.reset()
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {"ok": True, "reset_ms": elapsed_ms}

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("munshi.service:app", host="127.0.0.1", port=8000, reload=False)
