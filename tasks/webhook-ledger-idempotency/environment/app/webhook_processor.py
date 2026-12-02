import json
import sqlite3

DB_PATH = "/app/data/ledger.db"
EVENTS_PATH = "/app/data/events.jsonl"


def process_webhook_batch(db_path: str = DB_PATH, events_path: str = EVENTS_PATH):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    with open(events_path, "r") as f:
        for line in f:
            if not line.strip():
                continue
            ev = json.loads(line)
            event_id = ev.get("event_id")
            tx_id = ev.get("tx_id")
            merchant_id = ev.get("merchant_id")
            event_type = ev.get("event_type")
            amount = ev.get("amount_cents", 0)
            ts = ev.get("occurred_at", 0)

            if event_type == "payment.authorized":
                cur.execute(
                    "INSERT OR REPLACE INTO transactions (tx_id, merchant_id, amount_cents, status, updated_at) VALUES (?, ?, ?, 'AUTHORIZED', ?)",
                    (tx_id, merchant_id, amount, ts),
                )
            elif event_type == "payment.captured":
                cur.execute(
                    "INSERT OR REPLACE INTO transactions (tx_id, merchant_id, amount_cents, status, updated_at) VALUES (?, ?, ?, 'CAPTURED', ?)",
                    (tx_id, merchant_id, amount, ts),
                )
                cur.execute(
                    "UPDATE accounts SET balance_cents = balance_cents + ? WHERE merchant_id = ?",
                    (amount, merchant_id),
                )
            elif event_type in ("payment.refunded", "payment.disputed"):
                new_status = "REFUNDED" if event_type == "payment.refunded" else "DISPUTED"
                cur.execute(
                    "UPDATE transactions SET status = ?, updated_at = ? WHERE tx_id = ?",
                    (new_status, ts, tx_id),
                )
                cur.execute(
                    "UPDATE accounts SET balance_cents = balance_cents - ? WHERE merchant_id = ?",
                    (amount, merchant_id),
                )

            cur.execute(
                "INSERT OR REPLACE INTO processed_webhooks (event_id, tx_id, event_type, processed_at_ts) VALUES (?, ?, ?, ?)",
                (event_id, tx_id, event_type, ts),
            )

    conn.commit()
    conn.close()


if __name__ == "__main__":
    process_webhook_batch()
