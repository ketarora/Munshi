# Limitations

This file is intentionally blunt. Do not remove warnings from the UI or pitch.

## Money and integrations

- **No real money moves.** Bill payment runs on `MockLedger`, labelled SANDBOX in
  every surface. Cashfree is not integrated: access terms and the current MCP/wallet
  contract were not verified, and Cashfree is not a hackathon sponsor.
- **Bills come from a fake biller by default.** `FakeBiller` reads the local
  `bills` table and a demo catalog (`bijli` ₹1,240, `paani` ₹750, `mobile` ₹299).
  No real utility biller is integrated. A live gateway can be enabled with
  `MUNSHI_BILLER_URL` and `MUNSHI_BILLER_API_KEY`; it must implement
  `docs/BILLER_CONTRACT.md`. If the biller is down or returns a bad payload, the
  call is refused and any pending transaction is cancelled (`revalidation_failed`).
- **Saved-beneficiary transfers are SIMULATED.** The child can save payees (for
  example two different people named Ramu) with per-transaction and daily caps.
  A parent request is matched only against saved payees; two matches ask the parent
  to choose. The charge goes to `PersistentLedger` (SIMULATED). No real UPI, IMPS or
  bank rail is connected. Unlike bills, the transfer amount is spoken by the parent;
  read-back, caps and child approval guard it. Unknown payees are still refused.
  Names are matched as saved text (Roman Hinglish / English); Devanagari names are
  not transliterated.
- **Multi-board meters use a demo catalog.** The six boards (MSEDCL, BESCOM, JVVNL,
  BRPL, DJB, Airtel Postpaid) and their parameter formats are demo metadata, not a
  real BBPS connection. A real biller gateway still needs a partner and a verified
  contract (`docs/BILLER_CONTRACT.md`).
- **Gas and medicine are simulated.** Fixed synthetic prices, no LPG distributor, no
  pharmacy. They exist to show the capability-plugin pattern, not fulfilment.
- **No telephony.** There is no inbound phone number, no live call interception, and
  no promise of call blocking. The demo uses a browser call simulator.
- **No WhatsApp or Telegram.** Adapters are stubs; the child device is a simulator.
  WhatsApp Business API needs business verification and templates that were not done.

## Voice

- Browser speech recognition depends on Chrome and its network service. It is LIVE
  in the sense that no mock is used, but it is not a benchmarked ASR vendor.
- **Haryanvi / regional dialect accuracy is unmeasured.** The 150-utterance NLU set is
  authored and synthetic. It shows the intent layer is testable and that no transfer
  request slips on that set; it is not a dialect WER study.
- TTS voice quality depends on the browser and operating system. The app picks
  Natural/Neural online voices (Edge) or Google voices (Chrome) when present, and
  falls back to the device's Hindi voice, which can sound robotic. No recorded
  human voice or paid TTS vendor is shipped, and no listening panel has rated the
  output.
- Understanding is rule-based and paraphrase-tolerant across Hindi, Hinglish and
  English (Hindi script payees are transliterated and fuzzy-matched). It is not an
  LLM and does not claim dialect ASR accuracy.
- There are no voice biometrics. Identity is the registered phone number hash.

## Security and auth

- The family console supports **hashed session tokens** from `POST /api/auth/login`
  (child phone + one-time code). A fixed **demo child token**
  (`NEXT_PUBLIC_MUNSHI_TOKEN`) also works while `MUNSHI_ALLOW_DEMO_TOKENS=true`;
  set it to `false` to require sessions. The login OTP is still a configured value
  (`MUNSHI_LOGIN_OTP`), not an SMS provider — real OTP delivery is not shipped.
- Rate limiting is now stored in SQLite (`rate_events`) and shared across workers on
  the same database; it is not a distributed limiter across separate databases.
- Webhook HMAC uses a demo secret from configuration. Rotate and store it properly
  before real use.
- `/api/metrics` requires `MUNSHI_ADMIN_TOKEN`; it is disabled until that is set.
- `/api/demo/reset` is open in the demo environment and requires the admin token in
  other environments.
- No independent penetration test has been run. Tests cover IDOR, limit-path abuse,
  tenant-scoped audit views, audit tampering, fuzzed JSON and PII scrubbing, but
  that is not a security audit.

## Verification gaps

- Automated visual-diff snapshots (`F-09`), Lighthouse audits (`F-10`), `pip-audit` and
  mutation testing were **not executed**. (Playwright E2E for J1–J7, `@axe-core/playwright`
  WCAG 2A/2AA checks, 360px responsive checks, and `npm audit --audit-level=high` pass.)
- Docker Compose was built and run on the development laptop after enabling
  CPU virtualization in BIOS: both images built, both containers became healthy,
  the 19-check live smoke test and the Playwright E2E suite passed against the
  containers. A fresh-clone run on a second machine is still unverified.
- The scale-up release added Postgres-ready boundaries, sessions, onboarding and
  ops endpoints, but the database is still SQLite. Postgres, real SMS OTP,
  telephony and live payment adapters remain gated on accounts or contracts; see
  `docs/SCALE_PLAN.md`.
- The 10× demo rehearsal (D-01) and fresh-clone test (R-05) have not been performed
  by a second person.
- Latency is measured in-process (see EVAL.md), not over a real phone network.

## Legal / policy

- Call recording disclosure is configurable and on by default in the demo copy.
- No legal conclusion about Indian data-protection obligations is made here. Review
  consent, retention and disclosures before any real deployment.
- The product does not give medical advice; medicine refill means reordering an item
  the family already set up.

## Cost

- No vendor pricing is claimed or estimated. With zero paid adapters, cost per call is
  the local compute cost only, which is not a useful production number.
