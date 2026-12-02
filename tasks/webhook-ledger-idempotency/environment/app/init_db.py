import os
import sqlite3

DB_PATH = "/app/data/ledger.db"


def init_database(db_path: str = DB_PATH):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.executescript("""
    CREATE TABLE accounts (
        merchant_id TEXT PRIMARY KEY,
        merchant_name TEXT NOT NULL,
        balance_cents INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE transactions (
        tx_id TEXT PRIMARY KEY,
        merchant_id TEXT NOT NULL,
        amount_cents INTEGER NOT NULL,
        status TEXT NOT NULL,
        updated_at INTEGER NOT NULL,
        FOREIGN KEY (merchant_id) REFERENCES accounts(merchant_id)
    );

    CREATE TABLE processed_webhooks (
        event_id TEXT PRIMARY KEY,
        tx_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        processed_at_ts INTEGER NOT NULL
    );

    CREATE TABLE dead_letter_events (
        event_id TEXT PRIMARY KEY,
        tx_id TEXT,
        reason TEXT NOT NULL
    );

    INSERT INTO accounts (merchant_id, merchant_name, balance_cents) VALUES
        ('MCH-100', 'Apex Modular Living', 500000),
        ('MCH-200', 'Vanguard Precision Tools', 250000),
        ('MCH-300', 'Kaveri Botanicals', 100000);
    """)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_database()
