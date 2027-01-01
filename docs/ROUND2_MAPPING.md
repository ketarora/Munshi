# Round 2 mapping — what serves the problem, and what was added

Required by `docs/BUILD_SPEC.md` §13. This file lists which modules answer the
problem and which new capability was added. The policy engine, money rules,
state machine, audit chain, approvals, call stage, trace view and test harness
were kept as they were.

## 1. Problem in one line

An elderly parent should be able to call Munshi in their own language and get
a family errand done, while the child who pays stays in control of money.
Round 2 adds the parts a real family needs before the demo is useful: the child
can sign in, a new family can join without editing fixtures, real due bills can
be fetched and linked, and the ledger and rate limits survive a restart.

## 2. New capabilities added in Round 2

| Capability | What it does | Where | Tests |
|---|---|---|---|
| Biller port | `BillerPort` with `fetch_due`, `list_due`, `mark_paid`. Default `FakeBiller` reads the local `bills` table and demo catalog (SIMULATED). `HttpBiller` calls a gateway with HMAC-signed requests when `MUNSHI_BILLER_URL` and `MUNSHI_BILLER_API_KEY` are set (LIVE). | `apps/api/munshi/adapters/billers.py`, `ports.py` | `tests/test_bills.py` B-01..B-09 |
| Bill sync and account linking | Child links a biller account (`POST /api/console/bills/link`) and syncs due bills (`POST /api/console/bills/sync`). A linked mobile account creates its demo bill. | `orchestrator.py`, `service.py`, `apps/web/components/ConsoleView.tsx` | `tests/test_bills.py`, `scripts/smoke_live.py` |
| Fail-closed revalidation | Before a payment or approval executes, the amount is fetched again. If the biller is down or the amount changed, the transaction is cancelled or reads back again. | `orchestrator.py`, `capabilities/pay_bill.py` | `tests/test_bills.py` B-05, B-06, B-08 |
| Child sign-in | Phone + OTP login issues a hashed session token with a TTL; logout revokes it. Demo tokens stay behind `MUNSHI_ALLOW_DEMO_TOKENS`. `/login` shows sign-in, sign-out and onboarding. | `service.py`, `db.py` (`sessions`), `apps/web/components/LoginView.tsx`, `apps/web/app/login/` | `tests/test_scale.py`, Playwright browser check |
| Self-serve onboarding | `POST /api/onboarding/family` creates a family, parent, child, limits and a child session. Bad phones, duplicates and per-txn > monthly are rejected. | `service.py`, `db.py` (`create_family`) | `tests/test_scale.py` |
| Persistent sandbox ledger | `PersistentLedger` stores idempotency keys in `ledger_entries`, so a double confirmation cannot execute twice, even after a restart. | `adapters/fakes.py` | `tests/test_scale.py` |
| Shared rate limits | Login attempts and call turns use DB-backed sliding windows (`rate_events`). A per-call lock serialises turns. | `db.py` (`rate_hit`), `orchestrator.py` | `tests/test_scale.py` |
| Tenant-scoped audit | `/api/audit` and trace `audit_rows` return only the caller's family rows. The global hash chain is still verified end to end. | `service.py`, `db.py` | `tests/test_scale.py` |
| Ops endpoints | `GET /api/ready` checks DB and audit chain; `GET /api/metrics` needs `MUNSHI_ADMIN_TOKEN`; every response has `X-Request-ID` and `/api/*` logs one JSON line. | `service.py`, `run.py` | `tests/test_scale.py` |
| Saved beneficiaries (allowlisted transfers) | Child saves a payee (name, role label, UPI ID as text, per-txn cap, daily cap) in the console. "Ramu ko 500 bhejo" matches saved payees only; two matches ask the parent to choose by voice or DTMF; one match goes to read-back and child approval over caps. Charged on `PersistentLedger` (SIMULATED). | `capabilities/pay_beneficiary.py`, `orchestrator.py`, `policy.py`, `db.py`, `ConsoleView.tsx` | `tests/test_disambiguation_and_bbps.py` T-02, T-04, T-05 |
| Multi-board meters (demo BBPS-style catalog) | Six demo boards with their own customer parameter fields. The child saves a meter (validated params, nickname). Several meters in one category ask the parent to choose. Saved meters replace the legacy demo bill for that category. SIMULATED demo catalog, not real BBPS. | `rupeepay.py` (`BBPS_BILLER_CATALOG`), `capabilities/pay_bill.py`, `orchestrator.py`, `ConsoleView.tsx` | `tests/test_disambiguation_and_bbps.py` T-01, T-03 |
| Paraphrase-tolerant understanding | Hindi / Hinglish / English paraphrases, synonyms, any word order, spoken amounts ("paanch sau") and Devanagari payee names with phonetic fuzzy matching for any saved payee. | `nlu.py`, `text.py`, `db.py` (`find_beneficiaries`), `orchestrator.py` | `tests/test_paraphrase.py` P-01..P-05 |
| Natural voice output | Picks Natural/Neural or Google device voices, chunks long replies, slower warm prosody; recognition keeps the best of 3 alternatives. | `apps/web/lib/voice.ts` | `apps/web/tests/e2e.mjs` + `tsc`/build |
| Docker one-command stack | `docker compose up --build` builds API and web images, waits for API health, and serves the full app on ports 8000 and 3000. | `docker-compose.yml`, `apps/api/Dockerfile`, `apps/web/Dockerfile` | `scripts/smoke_live.py`, `apps/web/tests/e2e.mjs` |

## 3. Which modules serve the problem

| Layer | Module | Role |
|---|---|---|
| Voice gateway | `apps/api/munshi/service.py` | Call start, turn, DTMF, end, console, trace, auth, bills, ops. |
| Understanding | `apps/api/munshi/nlu.py` | Rule-based intent parser; schema guard discards unknown or injected output. |
| Policy | `apps/api/munshi/policy.py` | Pure 13-rule deterministic decision table. |
| Money | `apps/api/munshi/capabilities/pay_bill.py`, `rupeepay.py` | Amount comes only from the biller or catalog, in integer paise. |
| State | `apps/api/munshi/statemachine.py`, `orchestrator.py` | Transaction states, read-back, approvals, revalidation, pause. |
| Audit | `apps/api/munshi/audit.py`, `db.py` | Append-only SHA-256 hash chain with `verify_audit()`. |
| Console | `apps/web/components/ConsoleView.tsx`, `LoginView.tsx` | Limits, approvals, bills card, pause, login, onboarding. |
| Call stage and trace | `apps/web/components/CallStage.tsx`, `apps/web/app/trace/` | Simulated call, captions, trace and audit view. |

To add the next capability, follow `docs/ROUND2_PLAYBOOK.md`: add one plugin
under `apps/api/munshi/capabilities/`, register it, allow its intent in the
proposal schema and NLU, add utterances and tests. No core rewrite is needed.

## 4. Honest limits after Round 2

- No real money moves. Payments run on `PersistentLedger`, labelled `SIMULATED`.
- Bills come from `FakeBiller` by default. No utility vendor is integrated.
  `HttpBiller` follows our own contract in `docs/BILLER_CONTRACT.md` and needs
  a partner gateway and keys.
- The login OTP is a configured value (`MUNSHI_LOGIN_OTP`), not an SMS provider.
- No telephony, WhatsApp or Telegram; the child side is a browser simulator.
- Gas and medicine remain simulated fixed-price capabilities.
- Saved-beneficiary transfers (for example to "Ramu") are SIMULATED on the sandbox
  ledger. No real UPI/IMPS is connected and the amount is spoken by the parent.
- The BBPS-style meter catalog is demo metadata (SIMULATED). No real board or BBPS
  gateway is connected.
- See `docs/LIMITATIONS.md` for the full list of gaps.

## 5. Verification

- `.venv/Scripts/python -m pytest -q -p no:warnings` → 160 passed.
- `scripts/smoke_live.py` → 30/30 checks passed against the local stack and the
  deployed API (the Docker stack was verified on the previous release).
- `apps/web` Playwright E2E + Axe + 360px check → passed against the local and
  deployed site (Docker stack verified on the previous release).
