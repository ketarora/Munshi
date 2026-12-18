# Bill fetching — how it works

This page answers one question: where does the bill amount come from?

## 1. The rule that never changes

The parent speaks **intent only** (`"bijli ka bill bhar do"`). The amount is
resolved by the biller adapter, read back, and re-fetched right before execution.
If the re-fetch fails or the amount changed, the transaction is cancelled and
nothing is charged. Money never comes from speech.

## 2. Default path (SIMULATED)

With no biller configuration, `FakeBiller` is used:

1. `bills` table in SQLite holds the due bills. The demo seed inserts synthetic
   rows (`bijli` ₹1,240, `paani` ₹750 for Devi; `bijli` ₹980 for Sharma).
2. `PayBill.resolve()` calls `FakeBiller.fetch_due(family_id, biller)`, which
   reads the unpaid row from `bills`.
3. The child can link an account from the console (`POST /api/console/bills/link`).
   In demo mode `FakeBiller.list_due()` creates a synthetic bill from
   `BILLER_CATALOG` (`bijli` ₹1,240, `paani` ₹750, `mobile` ₹299) and marks its
   source as `demo_catalog`.
4. `POST /api/console/bills/sync` calls `list_due()` and upserts the result into
   `bills`. Every sync writes an audit event (`bills.synced`).
5. After a successful charge, `mark_paid()` marks the bill paid; it moves to
   `bill_history`.

Every surface labels this path `SIMULATED`. No real utility biller is called.

## 3. Live gateway path (LIVE)

Set both environment variables to switch the adapter:

```bash
MUNSHI_BILLER_URL=https://biller-gateway.example.com
MUNSHI_BILLER_API_KEY=replace-with-a-long-random-secret
MUNSHI_BILLER_TIMEOUT=5
```

`build_biller()` then returns `HttpBiller` (`name=http-biller`, `mode=LIVE`).
The gateway must implement this contract. It is **our** contract; no vendor API
shape is assumed.

### `GET /v1/bills?family_id=<id>`

Headers:

| Header | Value |
|---|---|
| `X-Munshi-Key` | the configured API key |
| `X-Munshi-Timestamp` | Unix seconds |
| `X-Munshi-Signature` | `sha256=` + hex HMAC-SHA256 of `"{timestamp}:{family_id}"` with the API key |

Response `200`:

```json
{
  "bills": [
    {
      "biller": "bijli",
      "account_no": "BRPL-4471",
      "amount_paise": 124000,
      "due_date": "2026-12-25"
    }
  ]
}
```

Rules: `amount_paise` must be a non-negative integer (no floats, no strings),
`biller` is one of `bijli`, `paani`, `mobile`, and every field is required. A
malformed payload, timeout, or non-2xx response raises `BillerUnavailable`.

### `POST /v1/bills/paid`

Body: `{"family_id": "...", "biller": "..."}`. Same headers, with the signature
computed over `"{timestamp}:{family_id}:{biller}"`. Called after a successful
charge. If this call fails, the charge stays settled and the failure is logged
as `bill.mark_paid_failed`; it does not turn a settled payment into `FAILED`.

## 4. What happens when the biller is down

- `POST /api/console/bills/sync` returns `503` with a plain message.
- A parent call that needs the biller is refused with
  `"Abhi biller se baat nahi ho rahi... Kuch nahi kata."`, the trace is marked
  `degraded: true`, and the child gets a notification.
- If the biller fails at read-back confirmation or at child approval, the
  transaction is cancelled with reason `revalidation_failed`. Nothing executes.

## 5. Console endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/console/bills` | child token | Due bills, paid history, linked accounts, adapter mode |
| `POST /api/console/bills/sync` | child token | Pull due bills from the active adapter |
| `POST /api/console/bills/link` | child token | Link a biller account, then sync |

All three are family-scoped. One family token cannot read or change another
family's bills.
