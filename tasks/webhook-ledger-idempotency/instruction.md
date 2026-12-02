# Fix Out-of-Order Webhook State Transitions, Missing-ID Dead-Lettering, and Atomic Replay in SQLite Payment Ledger

You are working in `/app`, which contains a Python payment webhook ingestion service (`/app/webhook_processor.py`), a database initializer (`/app/init_db.py`), and a batch of raw webhook delivery logs (`/app/data/events.jsonl`).

In production, payment gateways deliver webhook events (`payment.authorized`, `payment.captured`, `payment.refunded`, `payment.disputed`) **at-least-once** and **out of chronological order**. Currently, `/app/webhook_processor.py` processes lines sequentially as they appear in the file, resulting in severe ledger corruption:
- Duplicate retries with the same `event_id` (or duplicate semantic transitions like two `payment.captured` events for the same `tx_id`) double-credit or double-debit merchant balances.
- Out-of-order deliveries (e.g., `payment.captured` arriving in the log before `payment.authorized`, or a stale `payment.captured` retry arriving *after* a transaction is already `REFUNDED`) corrupt transaction states and merchant balances.
- Malformed events (including events missing `event_id`, non-string/unhashable field types like `[]` or `{}`, or other invalid fields) or orphan events crash or silently vanish instead of being logged to `dead_letter_events`.

## Your Task

Refactor `/app/webhook_processor.py` (exposing `process_webhook_batch(db_path: str, events_path: str)` and running cleanly via `python3 /app/webhook_processor.py`) to meet these exact requirements:

1. **Deterministic Missing-ID Handling & Dead-Letter Queue (`dead_letter_events`):**
   - Required fields for every event: `event_id`, `tx_id`, `merchant_id`, `event_type`, `amount_cents`, `occurred_at`.
   - If `event_id` is missing, null, not a string, or empty/whitespace, assign a deterministic synthetic ID of the form:
     `"MISSING_ID:" + sha256(canonical_json_of_raw_event)[:16]` (where `canonical_json_of_raw_event = json.dumps(ev, sort_keys=True, separators=(",", ":"))`), and record it in `dead_letter_events(event_id, tx_id, reason)` with `reason = "INVALID_PAYLOAD"`. (If `tx_id` is a non-empty string, store `tx_id.strip()`; otherwise store `None`). Because the synthetic ID is content-addressed, replaying the exact same nameless event is idempotent.
   - Do not apply state or balance changes for invalid events; insert a row into `dead_letter_events(event_id, tx_id, reason)` (skipping any `event_id` already present in `dead_letter_events` or `processed_webhooks`):
     - `"INVALID_PAYLOAD"`: Missing/null/empty required fields, non-string `tx_id` / `merchant_id` / `event_type` (e.g., lists `[]` or dicts `{}` must not raise `TypeError` and must be caught as `INVALID_PAYLOAD`), unknown `merchant_id` (not in `accounts`), unknown `event_type`, non-integer `amount_cents` (booleans are not valid ints) or `amount_cents <= 0`, or non-integer `occurred_at`.
     - `"ORPHAN_TRANSACTION"`: `payment.captured`, `payment.refunded`, or `payment.disputed` where `tx_id` has no valid `payment.authorized` record in `transactions` or in the current batch.
     - `"INVALID_TRANSITION"`: `payment.refunded` or `payment.disputed` on a transaction that was only `AUTHORIZED` (never `CAPTURED`), a conflict between `REFUNDED` and `DISPUTED` on the same `tx_id`, or an `amount_cents` / `merchant_id` mismatch against the authorized transaction.

2. **Idempotency & Replay Protection (`processed_webhooks`):**
   - Every valid event that is applied (or accepted as an idempotent semantic duplicate of an already-applied transition) must have its `event_id` recorded in `processed_webhooks(event_id, tx_id, event_type, processed_at_ts)`, where `processed_at_ts` is the event's integer `occurred_at` timestamp.
   - If an `event_id` is already present in `processed_webhooks` or `dead_letter_events` (or appears multiple times in the same batch), silently skip the duplicate with **zero** effect on `transactions`, `accounts`, `processed_webhooks`, or `dead_letter_events`.

3. **Causal Ordering & State Machine Enforcement:**
   - Events for a `tx_id` in a batch may arrive out of chronological order. Group valid events by `tx_id` and sort them by causal lifecycle stage (`payment.authorized` [1] -> `payment.captured` [2] -> `payment.refunded` / `payment.disputed` [3]), breaking ties by ascending `occurred_at`, then lexicographically ascending `event_id`. Stage takes precedence even when timestamps run backwards.
   - Set `transactions.updated_at` to the authorization timestamp on creation. On a status change, use `max(previous updated_at, occurred_at)`. Duplicates and rejected events leave the timestamp unchanged.
   - Valid transaction lifecycle (`transactions.status`): `AUTHORIZED` -> `CAPTURED` -> `REFUNDED` or `DISPUTED`.
   - `REFUNDED` and `DISPUTED` are terminal states. Once a transaction reaches `REFUNDED`, a `payment.disputed` event for that `tx_id` is an `"INVALID_TRANSITION"` (and vice versa).
   - Duplicate semantic transitions with a *new* `event_id` (e.g., a second `payment.captured` with matching `merchant_id` and `amount_cents` when the transaction is already `CAPTURED`, `REFUNDED`, or `DISPUTED`, or a second matching `payment.authorized`) are idempotent no-ops: record the new `event_id` in `processed_webhooks` without changing `accounts.balance_cents` or reverting `transactions.status`.

4. **Merchant Account Balance Accounting (Integer Cents):**
   - `payment.authorized`: Inserts `AUTHORIZED` row in `transactions`. Does **not** change `accounts.balance_cents`.
   - `payment.captured`: Requires `AUTHORIZED` state and matching `merchant_id` & `amount_cents`. Transitions to `CAPTURED` and **adds** `amount_cents` to `accounts.balance_cents`.
   - `payment.refunded` / `payment.disputed`: Requires `CAPTURED` state and matching `merchant_id` & `amount_cents`. Transitions to `REFUNDED` / `DISPUTED` and **subtracts** `amount_cents` from `accounts.balance_cents`.

5. **Atomicity:**
   - The entire batch in `process_webhook_batch(db_path, events_path)` must execute inside a single atomic database transaction. If any database error, trigger/constraint violation, or malformed JSON line occurs mid-batch (even *after* earlier SQL `INSERT` or `UPDATE` statements have executed within the batch), roll back all writes from that batch and raise an exception to the caller. Preserve all prior batches.

Submit all implementation changes in /app/webhook_processor.py. The verifier copies this file into a fresh environment with the original inputs and dependencies.
