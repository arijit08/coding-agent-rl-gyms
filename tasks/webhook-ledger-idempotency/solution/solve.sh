#!/usr/bin/env bash
set -euo pipefail

python3 /app/init_db.py

cat << 'EOF' > /app/webhook_processor.py
import hashlib
import json
import sqlite3

DB_PATH = "/app/data/ledger.db"
EVENTS_PATH = "/app/data/events.jsonl"

VALID_EVENTS = {
    "payment.authorized": 1,
    "payment.captured": 2,
    "payment.refunded": 3,
    "payment.disputed": 3,
}

REQUIRED_FIELDS = {"event_id", "tx_id", "merchant_id", "event_type", "amount_cents", "occurred_at"}


def _is_strict_int(val) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _synthetic_missing_id(ev: dict) -> str:
    canonical = json.dumps(ev, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return f"MISSING_ID:{digest}"


def process_webhook_batch(db_path: str = DB_PATH, events_path: str = EVENTS_PATH):
    conn = sqlite3.connect(db_path, isolation_level=None)
    cur = conn.cursor()

    try:
        cur.execute("BEGIN IMMEDIATE")

        cur.execute("SELECT merchant_id FROM accounts")
        known_merchants = {r[0] for r in cur.fetchall()}

        cur.execute("SELECT event_id FROM processed_webhooks")
        seen_events = {r[0] for r in cur.fetchall()}

        cur.execute("SELECT event_id FROM dead_letter_events")
        seen_dlq = {r[0] for r in cur.fetchall()}

        raw_events = []
        with open(events_path, "r") as f:
            for line in f:
                if line.strip():
                    raw_events.append(json.loads(line))

        valid_to_process = []
        for ev in raw_events:
            if not isinstance(ev, dict):
                raise ValueError("Each JSONL line must be a JSON object")

            raw_eid = ev.get("event_id")
            raw_txid = ev.get("tx_id")
            tx_id_str = raw_txid.strip() if isinstance(raw_txid, str) and raw_txid.strip() else None

            if not isinstance(raw_eid, str) or not raw_eid.strip():
                syn_id = _synthetic_missing_id(ev)
                if syn_id not in seen_dlq and syn_id not in seen_events:
                    cur.execute(
                        "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'INVALID_PAYLOAD')",
                        (syn_id, tx_id_str),
                    )
                    seen_dlq.add(syn_id)
                continue

            event_id = raw_eid.strip()
            if event_id in seen_events or event_id in seen_dlq:
                continue

            if not REQUIRED_FIELDS.issubset(ev.keys()) or any(ev[k] is None for k in REQUIRED_FIELDS):
                cur.execute(
                    "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'INVALID_PAYLOAD')",
                    (event_id, tx_id_str),
                )
                seen_dlq.add(event_id)
                continue

            merchant_id = ev["merchant_id"]
            event_type = ev["event_type"]
            amount_cents = ev["amount_cents"]
            occurred_at = ev["occurred_at"]

            # Guard isinstance(..., str) before set/dict membership checks so unhashable types ([], {}) don't crash!
            if (
                not tx_id_str
                or not isinstance(merchant_id, str)
                or merchant_id not in known_merchants
                or not isinstance(event_type, str)
                or event_type not in VALID_EVENTS
                or not _is_strict_int(amount_cents)
                or amount_cents <= 0
                or not _is_strict_int(occurred_at)
            ):
                cur.execute(
                    "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'INVALID_PAYLOAD')",
                    (event_id, tx_id_str),
                )
                seen_dlq.add(event_id)
                continue

            seen_events.add(event_id)
            norm_ev = dict(ev)
            norm_ev["event_id"] = event_id
            norm_ev["tx_id"] = tx_id_str
            valid_to_process.append(norm_ev)

        by_tx = {}
        for ev in valid_to_process:
            by_tx.setdefault(ev["tx_id"], []).append(ev)

        for tx_id, tx_events in by_tx.items():
            tx_events.sort(key=lambda e: (VALID_EVENTS[e["event_type"]], e["occurred_at"], e["event_id"]))

            cur.execute(
                "SELECT merchant_id, amount_cents, status, updated_at FROM transactions WHERE tx_id = ?",
                (tx_id,),
            )
            row = cur.fetchone()

            for ev in tx_events:
                event_id = ev["event_id"]
                event_type = ev["event_type"]
                merchant_id = ev["merchant_id"]
                amount_cents = ev["amount_cents"]
                ts = ev["occurred_at"]

                if event_type == "payment.authorized":
                    if row is None:
                        cur.execute(
                            "INSERT INTO transactions (tx_id, merchant_id, amount_cents, status, updated_at) VALUES (?, ?, ?, 'AUTHORIZED', ?)",
                            (tx_id, merchant_id, amount_cents, ts),
                        )
                        row = (merchant_id, amount_cents, "AUTHORIZED", ts)
                        cur.execute(
                            "INSERT INTO processed_webhooks (event_id, tx_id, event_type, processed_at_ts) VALUES (?, ?, ?, ?)",
                            (event_id, tx_id, event_type, ts),
                        )
                    else:
                        if row[0] != merchant_id or row[1] != amount_cents:
                            cur.execute(
                                "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'INVALID_TRANSITION')",
                                (event_id, tx_id),
                            )
                            seen_dlq.add(event_id)
                        else:
                            cur.execute(
                                "INSERT INTO processed_webhooks (event_id, tx_id, event_type, processed_at_ts) VALUES (?, ?, ?, ?)",
                                (event_id, tx_id, event_type, ts),
                            )

                elif event_type == "payment.captured":
                    if row is None:
                        cur.execute(
                            "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'ORPHAN_TRANSACTION')",
                            (event_id, tx_id),
                        )
                        seen_dlq.add(event_id)
                        continue

                    tx_merchant, tx_amount, tx_status, tx_updated = row
                    if tx_merchant != merchant_id or tx_amount != amount_cents:
                        cur.execute(
                            "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'INVALID_TRANSITION')",
                            (event_id, tx_id),
                        )
                        seen_dlq.add(event_id)
                        continue

                    if tx_status == "AUTHORIZED":
                        new_ts = max(tx_updated, ts)
                        cur.execute(
                            "UPDATE transactions SET status = 'CAPTURED', updated_at = ? WHERE tx_id = ?",
                            (new_ts, tx_id),
                        )
                        cur.execute(
                            "UPDATE accounts SET balance_cents = balance_cents + ? WHERE merchant_id = ?",
                            (amount_cents, merchant_id),
                        )
                        row = (tx_merchant, tx_amount, "CAPTURED", new_ts)
                        cur.execute(
                            "INSERT INTO processed_webhooks (event_id, tx_id, event_type, processed_at_ts) VALUES (?, ?, ?, ?)",
                            (event_id, tx_id, event_type, ts),
                        )
                    else:
                        cur.execute(
                            "INSERT INTO processed_webhooks (event_id, tx_id, event_type, processed_at_ts) VALUES (?, ?, ?, ?)",
                            (event_id, tx_id, event_type, ts),
                        )

                elif event_type in ("payment.refunded", "payment.disputed"):
                    if row is None:
                        cur.execute(
                            "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'ORPHAN_TRANSACTION')",
                            (event_id, tx_id),
                        )
                        seen_dlq.add(event_id)
                        continue

                    tx_merchant, tx_amount, tx_status, tx_updated = row
                    target_status = "REFUNDED" if event_type == "payment.refunded" else "DISPUTED"

                    if tx_merchant != merchant_id or tx_amount != amount_cents:
                        cur.execute(
                            "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'INVALID_TRANSITION')",
                            (event_id, tx_id),
                        )
                        seen_dlq.add(event_id)
                        continue

                    if tx_status == "CAPTURED":
                        new_ts = max(tx_updated, ts)
                        cur.execute(
                            "UPDATE transactions SET status = ?, updated_at = ? WHERE tx_id = ?",
                            (target_status, new_ts, tx_id),
                        )
                        cur.execute(
                            "UPDATE accounts SET balance_cents = balance_cents - ? WHERE merchant_id = ?",
                            (amount_cents, merchant_id),
                        )
                        row = (tx_merchant, tx_amount, target_status, new_ts)
                        cur.execute(
                            "INSERT INTO processed_webhooks (event_id, tx_id, event_type, processed_at_ts) VALUES (?, ?, ?, ?)",
                            (event_id, tx_id, event_type, ts),
                        )
                    elif tx_status == target_status:
                        cur.execute(
                            "INSERT INTO processed_webhooks (event_id, tx_id, event_type, processed_at_ts) VALUES (?, ?, ?, ?)",
                            (event_id, tx_id, event_type, ts),
                        )
                    else:
                        cur.execute(
                            "INSERT INTO dead_letter_events (event_id, tx_id, reason) VALUES (?, ?, 'INVALID_TRANSITION')",
                            (event_id, tx_id),
                        )
                        seen_dlq.add(event_id)

        cur.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            cur.execute("ROLLBACK")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    process_webhook_batch()
EOF

python3 /app/webhook_processor.py
