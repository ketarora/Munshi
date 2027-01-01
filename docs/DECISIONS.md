# Decisions

Every entry records what was chosen, why, and what it costs. Where a claim could
not be verified, the build stays behind an adapter instead of guessing.

## D-01 — Deterministic rule NLU is the default; the LLM is optional

**Decision:** `RuleUnderstanding` is the live path. `AnthropicUnderstanding` exists
but raises `NotConfigured` without a key and model id.
**Why:** the demo must run with zero accounts; intent extraction must be testable;
no model ids or pricing are invented. The schema guard accepts either adapter.
**Cost:** the rule parser is narrower than an LLM. The 150-utterance eval measures
the authored set, not open-world generalisation.

## D-02 — Payments use MockLedger; no Cashfree integration

**Decision:** `MockLedger` with idempotency and failure injection; `CashfreePayments`
is a stub.
**Why:** public reporting says agent wallets currently support bill payments only and
does not establish hackathon access; Cashfree is not a sponsor. The core must not
depend on an unverified contract.
**Cost:** no real money demo. Every surface says SANDBOX/SIMULATED.

## D-03 — Browser speech is the voice layer

**Decision:** Web Speech API for ASR and `speechSynthesis` for TTS in Chrome; server
ASR/TTS adapters are stubs.
**Why:** genuinely live voice with no credentials, and the demo runs on the machine.
**Cost:** Chrome-dependent; no measured Haryanvi accuracy; no telephony. Dialect
accuracy must be measured before any claim.

## D-04 — SQLite, not Postgres

**Decision:** one SQLite connection behind a lock, repository methods on `Database`.
**Why:** zero setup, fast tests, deterministic fixtures; well inside demo load.
**Cost:** not a multi-tenant production datastore. Repository boundaries keep a
Postgres swap contained.

## D-05 — Next.js App Router, Tailwind v4 tokens, Three.js 3D & Framer Motion

**Decision:** Next 16 + React 19, custom design tokens in `globals.css` with Tailwind v4,
interactive React Three Fiber 3D scenes (`VoiceCore3D`, `BudgetVault3D`, `AuditChain3D`,
`SpatialAtmosphere3D`), Framer Motion transitions, and bespoke editorial imagery.
**Why:** the brief asks for a distinctive, current, classy surface with spatial 3D depth
and editorial craft rather than a default component-library template. All 3D scenes use
self-contained procedural lighting behind a `WebGLGuard` boundary and respect
`prefers-reduced-motion`.
**Cost:** requires WebGL for 3D enhancement (falls back cleanly to static accessible UI).

## D-06 — Money amounts are never taken from speech

**Decision:** `pay_bill` resolves the amount from the biller; its slots schema has
only `biller`. The same rule applies to gas and medicine (catalog price).
**Why:** “5,000 heard as 50,000” is the obvious judge attack. Removing the numeric
slot removes the class of bug.
**Cost:** the parent cannot pay an arbitrary amount. That is intended for this product.

## D-07 — Duplicate guard is scoped to one call, 60 seconds

**Decision:** `_recent_duplicate` checks successful transactions in the same call
within a short window.
**Why:** replaying a confirmation must not double-pay, but a second medicine order
next week (or a second call today) is legitimate. Cross-call duplicate suppression
broke real usage.
**Cost:** the same request repeated in separate calls is allowed; caps and approvals
still apply.

## D-08 — Approvals expire, never auto-approve

**Decision:** default TTL 900s, configurable. Expiry writes EXPIRED, notifies the
parent truthfully, never executes.
**Why:** silence is not consent. A late approval after expiry is rejected with a
clear message.

## D-09 — Identity = registered phone hash, not voice biometrics

**Decision:** caller verification by hashed number; no voiceprint claim. Unknown
callers get a refusal and a rate-limited audit event.
**Why:** voice anti-spoofing is not something to hand-wave in a hackathon.
**Cost:** SIM-swap or shared handsets are out of scope; documented.

## D-10 — Simulated capabilities use fixed synthetic prices

**Decision:** gas ₹1,100; medicine catalog ₹380–₹640.
**Why:** deterministic tests and honest demos. No market price is presented as real.
**Cost:** not a live LPG/pharmacy flow.

## D-11 — Demo child auth is a fixed token

**Decision:** `X-Munshi-Token` maps to a seeded family; the browser reads
`NEXT_PUBLIC_MUNSHI_TOKEN`.
**Why:** the console must be testable without an identity provider.
**Cost:** NOT production auth. A public build would leak the token; documented in
LIMITATIONS and in the code.

## D-12 — Browser E2E and Axe accessibility run via Playwright + Edge

**Decision:** ship `apps/web/tests/e2e.mjs` covering J1–J7, DTMF, Reset Demo,
`@axe-core/playwright` WCAG 2A/2AA contrast checks across `/`, `/console`, and `/trace`,
and 360px/1440px responsive overflow assertions.
**Why:** catches real CSS contrast, focus, and end-to-end integration bugs across
backend and frontend before demo day.
**Cost:** visual pixel-diff snapshots (`F-09`) and Lighthouse budgets (`F-10`) remain
manual/unrun in this pass; listed in `TEST_MATRIX.md`.

## D-13 — No claim of Cashfree access, invite status, or ASR accuracy

**Decision:** all three are marked unverified; the demo does not build on them.
**Why:** the team’s critique was correct; unverified claims are a judging risk.

## D-14 — Child auth uses hashed session tokens; demo tokens are a flag

**Decision:** `POST /api/auth/login` accepts the child phone plus a configured OTP
and issues a `mns_` session token. Only its SHA-256 hash is stored, with a TTL.
`POST /api/auth/logout` revokes it. Legacy `X-Munshi-Token` demo tokens still work
while `MUNSHI_ALLOW_DEMO_TOKENS=true` (default for the demo).
**Why:** the prototype shipped a fixed token to the browser. Sessions give
revocation and expiry without breaking the demo.
**Cost:** the OTP is still a config value, not an SMS provider; real OTP delivery
needs a provider account and template approval.

## D-15 — Self-serve family onboarding is an API

**Decision:** `POST /api/onboarding/family` creates the family, parent, child,
limits and a child session in one call; `/login` exposes it in the UI.
**Why:** a product needs a way to add the second family without editing fixtures.
**Cost:** no billing, KYC or multi-child support yet.

## D-16 — Sandbox ledger and rate limits persist in SQLite

**Decision:** `PersistentLedger` stores idempotency keys in `ledger_entries`;
`DbRateLimiter` uses the `rate_events` table. Per-call turns acquire a lock.
**Why:** in-memory idempotency and limits reset on restart and do not share state
across workers. A double-tapped confirmation must not double-execute.
**Cost:** writes go through the single SQLite lock; a Postgres repository is the
next step for horizontal scale.

## D-17 — Audit views are family-scoped; the chain stays global

**Decision:** `/api/audit` and trace `audit_rows` filter by `audit_log.family_id`.
`verify_audit()` still verifies the full chain.
**Why:** one family token must never read another family’s events.
**Cost:** older rows written before the migration keep a null `family_id` until
rewritten; the demo reset rebuilds them.

## D-19 — Bill fetching sits behind a biller adapter; revalidation fails closed

**Decision:** `BillerPort` has `fetch_due`, `list_due` and `mark_paid`. The default
`FakeBiller` is SIMULATED (local `bills` table + demo catalog). `HttpBiller` is
LIVE only when `MUNSHI_BILLER_URL` and `MUNSHI_BILLER_API_KEY` are set and follows
`docs/BILLER_CONTRACT.md` with HMAC-signed requests. If the biller cannot be
reached at read-back confirmation or child approval, the transaction is cancelled
with reason `revalidation_failed` and nothing is charged.
**Why:** the amount must come from a trusted source, and a failed re-check must
never fall back to a stale amount.
**Cost:** no real utility vendor is integrated; the gateway contract is ours and
needs a partner to implement it.

## D-18 — Readiness, metrics and request ids

**Decision:** `GET /api/ready` checks the database and audit chain;
`GET /api/metrics` returns counters and adapter modes behind `MUNSHI_ADMIN_TOKEN`;
every response carries `X-Request-ID` and `/api/*` requests log one JSON line.
**Why:** a deployed service needs liveness, counters and a traceable request id.
**Cost:** metrics are process-local counters from SQLite, not a Prometheus
histogram; log shipping is still external.

## D-20 — Saved beneficiaries: allowlisted transfers, still SIMULATED

**Decision:** The child can save payees (`name`, `label` such as "Ramu · Dudhwala",
`upi_id`, per-transaction cap, daily cap) in the Family Console. A parent request
like "Ramu ko 500 bhejo" matches only saved payees. Two or more matches ask the
parent to choose (voice or DTMF 1–5). One match goes to read-back. The transfer is
charged on `PersistentLedger` (SIMULATED); no real UPI/IMPS rail is connected.
The policy engine enforces the family cap, the per-beneficiary per-transaction cap
and a per-beneficiary daily cap (`P-PER-TXN-CAP`, `P-DAILY-CAP`). Over a cap needs
the child's approval. Unknown payees are still refused (`unsupported_transfer`).
**Why:** families already send small amounts to regular helpers (milkman, driver).
Hiding that need pushed users to unofficial workarounds. Named saved payees with
caps keep the child in control and remove name ambiguity.
**Cost:** unlike bills, the amount for a saved-payee transfer is spoken by the
parent. Read-back plus caps plus the child's approval are the safety net. Real
UPI/IMPS needs a regulated partner and bank-grade KYC, which is not shipped.
Beneficiary matching uses the saved name/label text (Roman Hinglish / English);
Devanagari names are not transliterated.

## D-21 — Multi-board meters use a demo BBPS-style catalog (SIMULATED)

**Decision:** `BBPS_BILLER_CATALOG` in `rupeepay.py` holds six demo boards
(MSEDCL, BESCOM, JVVNL, BRPL, DJB, Airtel Postpaid) with the customer parameter
fields each board expects. The child picks a board and nickname, enters the
parameters and saves a meter. The parameters are validated by pattern, then the
meter is stored in `family_billers` with a demo amount. Paying that meter uses
the stored amount and marks it paid. Saved meters replace the legacy demo bill
for that category; after all saved meters are paid, the call refuses instead of
falling back to the old demo bill.
**Why:** a real home has more than one meter (home, shop) and forms differ by
board. This shows the capability without inventing an integration.
**Cost:** this is not a real BBPS connection. Board parameter formats are demo
catalog metadata, not verified against live board APIs. A real gateway must sit
behind an adapter with a verified contract.

## D-22 — Understanding is paraphrase-first, not phrase-list-first

**Decision:** The rule parser reads meaning from Hindi, Hinglish and English
sentences in any common word order. It handles synonyms and actions ("jama",
"chuka", "clear", "settle", "recharge", "paid"), English transfer forms ("send 500
rupees to Ramu", "transfer 500 to Ramu"), "ke liye" and "ko/को" forms, spoken
amounts ("paanch sau", "do hazaar", "₹500", Devanagari digits), and polite or
negative wording. Saved payees are matched by a phonetic key: Devanagari names
are transliterated and fuzzy-matched, so "रामू" matches "Ramu" and "Dudhvala"
matches "Dudhwala". Option selection accepts ordinals in Hindi/English (and
Devanagari digits), role labels and fuzzy role words. A repeated full request is
never treated as an option pick.
**Why:** a real parent does not speak in fixed demo sentences. Voice input also
returns Devanagari and small spelling differences.
**Cost:** it is still a deterministic parser with a fixed intent list. Unknown
capabilities are refused, amounts still never auto-execute, and the policy engine
still decides. No LLM or dialect ASR accuracy claim is made.

## D-23 — Voice output picks a natural device voice; recognition returns alternatives

**Decision:** `apps/web/lib/voice.ts` ranks voices: Natural/Neural online voices
first, then Google voices, then any `hi-IN` voice. It splits long replies into
sentence chunks so the browser does not cut them, and speaks slightly slowly
(rate 0.94, pitch 1.02). Speech recognition asks for 3 alternatives and keeps
the highest-confidence transcript.
**Why:** local SAPI voices sound robotic (the "AI voice"), and long utterances
can cut off in Chrome/Edge.
**Cost:** the voice list belongs to the device and browser. Edge online Natural
voices need a network connection. No recorded human voice or paid TTS vendor is
shipped, and voice quality has not been judged by a listening panel.
