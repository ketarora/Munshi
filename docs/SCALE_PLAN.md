# Scale plan — prototype to product

Written as a CTO review of the codebase on 2026-12-17. It separates what is
already shipped and tested from what still needs an external account, a signed
contract, or a second machine. Nothing here claims a capability that is not in
the repository.

## 1. Where the prototype stood

The prototype was a strong single-tenant demo:

- One SQLite connection, demo child token in the browser, no session lifecycle.
- In-memory rate limiter and in-memory sandbox ledger: limits and idempotency
  reset on restart.
- Audit rows returned to any console token were global, not family-scoped.
- No self-serve way to create a family; only the two seeded families existed.
- No readiness or metrics endpoint; no request correlation id.
- `Settings.from_env()` existed but `create_app()` did not use it.

## 2. What shipped in this release (verified)

| Area | Change | Where |
|---|---|---|
| Auth | `POST /api/auth/login` (child phone + OTP), hashed session tokens with TTL, `POST /api/auth/logout`, `GET /api/auth/me`. Legacy demo tokens stay behind `MUNSHI_ALLOW_DEMO_TOKENS` (default on for the demo). | `apps/api/munshi/service.py`, `db.py` (`sessions`) |
| Onboarding | `POST /api/onboarding/family` creates family, parent, child, limits and a child session in one call. Rejects bad phones, duplicate numbers and per-txn > monthly. | `service.py`, `db.create_family` |
| Persistence | Sandbox ledger moved to SQLite (`ledger_entries`): idempotency survives restarts. WAL, `busy_timeout`, forward migration for `audit_log.family_id`. | `adapters/fakes.py` (`PersistentLedger`), `db.py` |
| Rate limits | DB-backed sliding window (`rate_events`) shared across workers; login attempts limited per phone hash. | `db.rate_hit`, `DbRateLimiter` |
| Concurrency | Per-call lock serialises turns so a double-tapped confirmation cannot double-execute. | `orchestrator.py` |
| Tenant isolation | `/api/audit` and trace `audit_rows` return only the caller's family rows. The global hash chain is still verified end to end. | `service.py`, `db.audit_rows(family_id=...)` |
| Ops | `GET /api/ready` (DB + audit chain), `GET /api/metrics` (admin token, counters + modes), `X-Request-ID` on every response, JSON request logs. | `service.py` |
| Config | `create_app()` and `Orchestrator` read `Settings.from_env()`. New env knobs: `MUNSHI_DB`, `MUNSHI_SESSION_TTL`, `MUNSHI_LOGIN_OTP`, `MUNSHI_ALLOW_DEMO_TOKENS`, `MUNSHI_ADMIN_TOKEN`, `MUNSHI_LOGIN_ATTEMPT_LIMIT`. | `config.py` |
| UI | `/login` page: child sign-in, new-family onboarding, sign-out. Session token stored in `localStorage`; demo token is the fallback. | `apps/web/components/LoginView.tsx` |
| Tests | 12 tests in `tests/test_scale.py` plus 10 bill-flow tests in `tests/test_bills.py`; full suite **100 passed**. | `tests/test_scale.py`, `tests/test_bills.py` |

## 3. What is still gated (honest gaps)

| Gap | Why it is not shipped | What unblocks it |
|---|---|---|
| Real OTP delivery | No SMS provider account or verified template. The login OTP is a config value (`MUNSHI_LOGIN_OTP`). | An SMS/WhatsApp provider account, DLT template approval, and a provider adapter behind the same `POST /api/auth/login` contract. |
| Postgres / horizontal scale | SQLite with WAL is enough for a pilot; repository methods are contained in `Database`. | A Postgres repository implementation and a migration; no core changes needed. |
| Real payments and biller APIs | No signed contract or verified API shape; `CashfreePayments` and `CashfreeBiller` remain stubs that refuse to run. | Verified vendor docs + credentials; swap the adapter, keep `MockLedger`/`PersistentLedger` for tests. |
| Telephony / WhatsApp | No inbound number or business verification. | A telephony provider with a signed webhook contract; the call gateway already takes text turns. |
| ASR/TTS vendors | Browser speech only; dialect accuracy unmeasured. | Recorded audio benchmark and a vendor adapter behind `ASRPort`/`TTSPort`. |
| Docker fresh-clone run | Docker Compose now builds and runs healthy on the development laptop; a second-machine run is untested. | Run `docker compose up --build` on a second machine and repeat the smoke test. |
| Independent security review | Tests cover IDOR, limit abuse, audit tamper, fuzz, replay; that is not a pen test. | External review before any public launch. |

## 4. Roadmap to a paid pilot

1. **Pilot-ready (next):** Postgres repository, real OTP adapter, admin console
   for family support, structured log shipping, backup/restore runbook.
2. **Money-ready:** verified biller + payment adapters in sandbox, reconciliation
   job against webhooks, daily settlement report, kill switch drill.
3. **Voice-ready:** recorded Hindi/Haryanvi audio benchmark, ASR/TTS vendor
   adapter, telephony webhook with signature verification, latency budget on a
   mid-range Android.
4. **Launch-ready:** independent security review, DPDP consent/retention review,
   incident runbook, on-call rotation, load test at target concurrency.

Each phase keeps the non-negotiables in `docs/BUILD_SPEC.md`: no invented vendor
facts, deterministic policy decides, money never comes from speech, and every
surface keeps its `LIVE` / `SANDBOX` / `SIMULATED` label.
