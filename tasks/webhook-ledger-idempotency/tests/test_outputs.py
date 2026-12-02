import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import tempfile

DB_PATH = "/app/data/ledger.db"
EVENTS_PATH = "/app/data/events.jsonl"
PROCESSOR_PATH = "/app/webhook_processor.py"
INIT_DB_PATH = "/app/init_db.py"

EXPECTED_PROCESSED_ROWS = {
    ("EVT-001", "TX-01", "payment.authorized", 1001),
    ("EVT-002", "TX-01", "payment.captured", 1005),
    ("EVT-003", "TX-02", "payment.captured", 1020),
    ("EVT-004", "TX-02", "payment.authorized", 1010),
    ("EVT-005", "TX-03", "payment.authorized", 1030),
    ("EVT-006", "TX-03", "payment.captured", 1035),
    ("EVT-007", "TX-03", "payment.captured", 1036),
    ("EVT-008", "TX-04", "payment.authorized", 1100),
    ("EVT-009", "TX-04", "payment.captured", 1110),
    ("EVT-010", "TX-04", "payment.refunded", 1120),
    ("EVT-011", "TX-04", "payment.captured", 1115),
    ("EVT-012", "TX-05", "payment.refunded", 2030),
    ("EVT-013", "TX-05", "payment.captured", 2020),
    ("EVT-014", "TX-05", "payment.authorized", 2010),
    ("EVT-015", "TX-06", "payment.authorized", 2100),
    ("EVT-016", "TX-06", "payment.captured", 2110),
    ("EVT-017", "TX-06", "payment.disputed", 2120),
    ("EVT-019", "TX-07", "payment.authorized", 3000),
    ("EVT-020", "TX-08", "payment.authorized", 3010),
    ("EVT-025", "TX-12", "payment.authorized", 3060),
}

EXPECTED_TRANSACTIONS = {
    "TX-01": ("MCH-100", 15000, "CAPTURED", 1005),
    "TX-02": ("MCH-100", 22000, "CAPTURED", 1020),
    "TX-03": ("MCH-100", 8000, "CAPTURED", 1035),
    "TX-04": ("MCH-200", 45000, "REFUNDED", 1120),
    "TX-05": ("MCH-200", 12000, "REFUNDED", 2030),
    "TX-06": ("MCH-200", 30000, "DISPUTED", 2120),
    "TX-07": ("MCH-300", 19500, "AUTHORIZED", 3000),
    "TX-08": ("MCH-300", 9000, "AUTHORIZED", 3010),
    "TX-12": ("MCH-300", 14000, "AUTHORIZED", 3060),
}

EXPECTED_DLQ = {
    "EVT-018": ("TX-06", "INVALID_TRANSITION"),
    "EVT-021": ("TX-08", "INVALID_TRANSITION"),
    "EVT-022": ("TX-99", "ORPHAN_TRANSACTION"),
    "EVT-023": ("TX-10", "INVALID_PAYLOAD"),
    "EVT-024": ("TX-11", "INVALID_PAYLOAD"),
    "EVT-026": ("TX-12", "INVALID_TRANSITION"),
}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def snapshot_all_tables(db_path: str) -> dict:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    snap = {}
    for table, order_col in [
        ("accounts", "merchant_id"),
        ("transactions", "tx_id"),
        ("processed_webhooks", "event_id"),
        ("dead_letter_events", "event_id"),
    ]:
        cur.execute(f"SELECT * FROM {table} ORDER BY {order_col}")
        snap[table] = cur.fetchall()
    conn.close()
    return snap


def expected_missing_id(ev: dict) -> str:
    canonical = json.dumps(ev, sort_keys=True, separators=(",", ":"))
    return "MISSING_ID:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def test_fresh_cli_execution_and_all_four_tables_full_details():
    subprocess.run(["python3", INIT_DB_PATH], check=True)
    res = subprocess.run(["python3", PROCESSOR_PATH], capture_output=True, text=True)
    assert res.returncode == 0, f"CLI execution failed: {res.stderr}"

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("SELECT merchant_id, balance_cents FROM accounts")
    balances = dict(cur.fetchall())
    assert balances == {"MCH-100": 545000, "MCH-200": 250000, "MCH-300": 100000}

    cur.execute("SELECT tx_id, merchant_id, amount_cents, status, updated_at FROM transactions")
    txs = {r[0]: (r[1], r[2], r[3], r[4]) for r in cur.fetchall()}
    assert txs == EXPECTED_TRANSACTIONS

    # Verify full (event_id, tx_id, event_type, processed_at_ts) tuples in processed_webhooks
    cur.execute("SELECT event_id, tx_id, event_type, processed_at_ts FROM processed_webhooks")
    processed_rows = set(cur.fetchall())
    assert processed_rows == EXPECTED_PROCESSED_ROWS

    cur.execute("SELECT event_id, tx_id, reason FROM dead_letter_events")
    dlq = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    assert dlq == EXPECTED_DLQ
    conn.close()


def test_full_batch_replay_invariance_across_all_four_tables():
    subprocess.run(["python3", INIT_DB_PATH], check=True)
    subprocess.run(["python3", PROCESSOR_PATH], check=True)
    before = snapshot_all_tables(DB_PATH)

    proc = load_module("webhook_processor", PROCESSOR_PATH)
    proc.process_webhook_batch(DB_PATH, EVENTS_PATH)
    after = snapshot_all_tables(DB_PATH)

    assert before == after, "Replaying batch mutated one or more database tables"


def test_exact_sha256_missing_ids_and_unhashable_field_types():
    """
    1. Verifies exact SHA-256 synthetic IDs for missing/null event_id events.
    2. Verifies that unhashable field types (like event_type: [] or merchant_id: {}) do NOT crash the batch,
       are recorded as INVALID_PAYLOAD in dead_letter_events, and allow subsequent valid events to succeed.
    """
    proc = load_module("webhook_processor", PROCESSOR_PATH)
    init_mod = load_module("init_db", INIT_DB_PATH)

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = os.path.join(tmpdir, "test.db")
        ev_file = os.path.join(tmpdir, "events.jsonl")
        init_mod.init_database(db_file)

        nameless_event = {
            "tx_id": "TX-NAMELESS",
            "merchant_id": "MCH-100",
            "event_type": "payment.authorized",
            "amount_cents": 12500,
            "occurred_at": 5000,
        }
        null_id_event = {
            "event_id": None,
            "tx_id": "TX-NULL-ID",
            "merchant_id": "MCH-100",
            "event_type": "payment.authorized",
            "amount_cents": 12500,
            "occurred_at": 5001,
        }
        unhashable_event_type = {
            "event_id": "EVT-LIST-TYPE",
            "tx_id": "TX-BAD-TYPE",
            "merchant_id": "MCH-100",
            "event_type": [],
            "amount_cents": 5000,
            "occurred_at": 5002,
        }
        unhashable_merchant = {
            "event_id": "EVT-DICT-MCH",
            "tx_id": "TX-BAD-MCH",
            "merchant_id": {},
            "event_type": "payment.authorized",
            "amount_cents": 5000,
            "occurred_at": 5003,
        }
        valid_event_after = {
            "event_id": "EVT-VALID-AFTER",
            "tx_id": "TX-GOOD-1",
            "merchant_id": "MCH-100",
            "event_type": "payment.authorized",
            "amount_cents": 9900,
            "occurred_at": 5004,
        }

        with open(ev_file, "w") as f:
            for item in [nameless_event, null_id_event, unhashable_event_type, unhashable_merchant, valid_event_after]:
                f.write(json.dumps(item) + "\n")

        proc.process_webhook_batch(db_file, ev_file)

        exp_id_1 = expected_missing_id(nameless_event)
        exp_id_2 = expected_missing_id(null_id_event)

        conn = sqlite3.connect(db_file)
        cur = conn.cursor()
        cur.execute("SELECT event_id, tx_id, reason FROM dead_letter_events")
        dlq = {r[0]: (r[1], r[2]) for r in cur.fetchall()}

        cur.execute("SELECT tx_id, merchant_id, amount_cents, status, updated_at FROM transactions")
        txs = {r[0]: (r[1], r[2], r[3], r[4]) for r in cur.fetchall()}

        cur.execute("SELECT event_id, tx_id, event_type, processed_at_ts FROM processed_webhooks")
        proc_rows = set(cur.fetchall())
        conn.close()

        assert dlq == {
            exp_id_1: ("TX-NAMELESS", "INVALID_PAYLOAD"),
            exp_id_2: ("TX-NULL-ID", "INVALID_PAYLOAD"),
            "EVT-LIST-TYPE": ("TX-BAD-TYPE", "INVALID_PAYLOAD"),
            "EVT-DICT-MCH": ("TX-BAD-MCH", "INVALID_PAYLOAD"),
        }
        assert txs == {"TX-GOOD-1": ("MCH-100", 9900, "AUTHORIZED", 5004)}
        assert proc_rows == {("EVT-VALID-AFTER", "TX-GOOD-1", "payment.authorized", 5004)}

        # Replay must be 100% invariant
        snap_before = snapshot_all_tables(db_file)
        proc.process_webhook_batch(db_file, ev_file)
        snap_after = snapshot_all_tables(db_file)
        assert snap_before == snap_after


def test_atomic_rollback_after_actual_database_writes():
    """
    Forces a database error AFTER earlier valid events in the same batch have already written
    to `transactions`, `accounts`, and `processed_webhooks` (via a SQLite BEFORE INSERT trigger
    that aborts on tx_id = 'ATX-2-FAIL' after 'ATX-1-OK' has already been inserted and captured).
    Verifies that all writes from 'ATX-1-OK' are rolled back atomically.
    """
    proc = load_module("webhook_processor", PROCESSOR_PATH)
    init_mod = load_module("init_db", INIT_DB_PATH)

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = os.path.join(tmpdir, "atomic_db_fail.db")
        ev_file = os.path.join(tmpdir, "atomic_events.jsonl")
        init_mod.init_database(db_file)

        # Install a trigger that raises an abort error ONLY when ATX-2-FAIL is inserted into transactions,
        # which happens AFTER ATX-1-OK has already been inserted, captured, and credited to MCH-100!
        conn = sqlite3.connect(db_file)
        conn.execute("""
            CREATE TRIGGER fail_on_second_tx
            BEFORE INSERT ON transactions
            WHEN NEW.tx_id = 'ATX-2-FAIL'
            BEGIN
                SELECT RAISE(ABORT, 'Simulated mid-batch DB failure after prior writes');
            END;
        """)
        conn.commit()
        conn.close()

        initial_snapshot = snapshot_all_tables(db_file)

        with open(ev_file, "w") as f:
            # First transaction (ATX-1-OK): valid authorize + capture + invalid DLQ row -> executes SQL writes first
            f.write(json.dumps({
                "event_id": "AT-DLQ-0",
                "tx_id": "ATX-BAD-0",
                "merchant_id": "MCH-100",
                "event_type": "payment.authorized",
                "amount_cents": -50,
                "occurred_at": 90,
            }) + "\n")
            f.write(json.dumps({
                "event_id": "AT-1",
                "tx_id": "ATX-1-OK",
                "merchant_id": "MCH-100",
                "event_type": "payment.authorized",
                "amount_cents": 25000,
                "occurred_at": 100,
            }) + "\n")
            f.write(json.dumps({
                "event_id": "AT-2",
                "tx_id": "ATX-1-OK",
                "merchant_id": "MCH-100",
                "event_type": "payment.captured",
                "amount_cents": 25000,
                "occurred_at": 110,
            }) + "\n")
            # Second transaction (ATX-2-FAIL): triggers DB abort during SQL execution
            f.write(json.dumps({
                "event_id": "AT-3",
                "tx_id": "ATX-2-FAIL",
                "merchant_id": "MCH-100",
                "event_type": "payment.authorized",
                "amount_cents": 10000,
                "occurred_at": 200,
            }) + "\n")

        failed = False
        try:
            proc.process_webhook_batch(db_file, ev_file)
        except Exception:
            failed = True
        assert failed, "Expected mid-batch DB trigger failure to raise an exception"

        post_failure_snapshot = snapshot_all_tables(db_file)
        assert initial_snapshot == post_failure_snapshot, (
            "Database writes from ATX-1-OK or AT-DLQ-0 were not rolled back after mid-batch DB failure!"
        )


def test_stage_timestamp_and_id_ordering():
    proc = load_module("webhook_processor", PROCESSOR_PATH)
    init = load_module("init_db", INIT_DB_PATH)
    # T1 has reversed stage timestamps and a terminal tie in reverse ID order.
    # T2 has conflicting terminal events where timestamp beats ID and input order.
    stream = [
        ("Z1", "T1", "disputed", 10),
        ("A1", "T1", "refunded", 10),
        ("C1", "T1", "captured", 20),
        ("U1", "T1", "authorized", 30),
        ("A2", "T2", "refunded", 90),
        ("Z2", "T2", "disputed", 80),
        ("C2", "T2", "captured", 70),
        ("U2", "T2", "authorized", 60),
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        db = os.path.join(tmpdir, "ledger.db")
        path = os.path.join(tmpdir, "stream.jsonl")
        init.init_database(db)
        original_accounts = snapshot_all_tables(db)["accounts"]
        with open(path, "w") as f:
            for eid, tx, kind, ts in stream:
                event = dict(event_id=eid, tx_id=tx, merchant_id="MCH-100",
                             event_type="payment." + kind, amount_cents=235, occurred_at=ts)
                f.write(json.dumps(event) + "\n")
        proc.process_webhook_batch(db, path)
        result = snapshot_all_tables(db)
        assert result["accounts"] == original_accounts
        assert result["transactions"] == [
            ("T1", "MCH-100", 235, "REFUNDED", 30),
            ("T2", "MCH-100", 235, "DISPUTED", 80),
        ]
        assert result["dead_letter_events"] == [
            ("A2", "T2", "INVALID_TRANSITION"),
            ("Z1", "T1", "INVALID_TRANSITION"),
        ]
        assert result["processed_webhooks"] == sorted(
            (eid, tx, "payment." + kind, ts)
            for eid, tx, kind, ts in stream if eid not in {"Z1", "A2"}
        )
        proc.process_webhook_batch(db, path)
        assert snapshot_all_tables(db) == result


def test_malformed_json_preserves_committed_batch_and_allows_retry():
    proc = load_module("webhook_processor", PROCESSOR_PATH)
    init = load_module("init_db", INIT_DB_PATH)
    with tempfile.TemporaryDirectory() as tmpdir:
        db = os.path.join(tmpdir, "ledger.db")
        path = os.path.join(tmpdir, "stream.jsonl")
        init.init_database(db)
        auth = dict(event_id="AUTH", tx_id="RETRY", merchant_id="MCH-100",
                    event_type="payment.authorized", amount_cents=125, occurred_at=10)
        capture = dict(auth, event_id="CAP", event_type="payment.captured", occurred_at=20)
        with open(path, "w") as f:
            f.write(json.dumps(auth) + "\n")
        proc.process_webhook_batch(db, path)
        before = snapshot_all_tables(db)
        assert before["transactions"] == [("RETRY", "MCH-100", 125, "AUTHORIZED", 10)]

        with open(path, "w") as f:
            f.write(json.dumps(capture) + "\n{broken json\n")
        try:
            proc.process_webhook_batch(db, path)
        except Exception:
            pass
        else:
            raise AssertionError("Malformed JSON must fail the batch")
        assert snapshot_all_tables(db) == before

        with open(path, "w") as f:
            f.write(json.dumps(capture) + "\n")
        proc.process_webhook_batch(db, path)
        after = snapshot_all_tables(db)
        assert after["transactions"] == [("RETRY", "MCH-100", 125, "CAPTURED", 20)]
        assert after["accounts"][0][2] == before["accounts"][0][2] + 125
        assert after["processed_webhooks"] == [
            ("AUTH", "RETRY", "payment.authorized", 10),
            ("CAP", "RETRY", "payment.captured", 20),
        ]
        assert after["dead_letter_events"] == []


if __name__ == "__main__":
    for fn in [
        test_fresh_cli_execution_and_all_four_tables_full_details,
        test_full_batch_replay_invariance_across_all_four_tables,
        test_exact_sha256_missing_ids_and_unhashable_field_types,
        test_atomic_rollback_after_actual_database_writes,
        test_stage_timestamp_and_id_ordering,
        test_malformed_json_preserves_committed_batch_and_allows_retry,
    ]:
        fn()
        print(f"PASSED: {fn.__name__}")
