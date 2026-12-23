"""Integration/security unit tests for Stage 3 core modules, atomic stock, idempotency, and payments."""
import json
import logging
import os
import sys
import psycopg2
import pytest

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from core.config import get_allowed_origins, is_allowed_origin
from core.logging_config import JsonLogFormatter
from core.shared_state import InMemoryStateStore
import database as db_mod


def test_allowed_origins_strict_in_production():
    prod_origins = get_allowed_origins(prod=True)
    assert "https://ketanstores.in" in prod_origins
    assert "http://localhost:5173" not in prod_origins
    assert is_allowed_origin("https://ketanstores.in", prod_origins, prod=True)
    assert not is_allowed_origin("https://kgs-store-evil.vercel.app", prod_origins, prod=True)
    assert not is_allowed_origin("http://localhost:5173", prod_origins, prod=True)

    dev_origins = get_allowed_origins(prod=False)
    assert is_allowed_origin("http://localhost:5173", dev_origins, prod=False)


def test_state_store_rate_limit_and_lockout():
    store = InMemoryStateStore()
    now = 1000.0
    assert store.check_and_record("ip:login", limit=2, window_seconds=60, now=now) is True
    assert store.check_and_record("ip:login", limit=2, window_seconds=60, now=now + 1) is True
    assert store.check_and_record("ip:login", limit=2, window_seconds=60, now=now + 2) is False
    # After window expires, allowed again
    assert store.check_and_record("ip:login", limit=2, window_seconds=60, now=now + 61) is True

    # Lockout after 5 failures
    for i in range(4):
        store.record_failure("phone:1", max_attempts=5, lock_seconds=900, now=now + i)
        assert store.is_locked("phone:1", now=now + i) == 0
    store.record_failure("phone:1", max_attempts=5, lock_seconds=900, now=now + 5)
    assert store.is_locked("phone:1", now=now + 10) > 0
    store.clear_lockout("phone:1")
    assert store.is_locked("phone:1", now=now + 10) == 0


def test_json_log_formatter_outputs_valid_json():
    fmt = JsonLogFormatter()
    rec = logging.LogRecord("kgs.test", logging.WARNING, __file__, 1, "Order %s low stock", ("#101",), None)
    parsed = json.loads(fmt.format(rec))
    assert parsed["level"] == "WARNING"
    assert parsed["message"] == "Order #101 low stock"
    assert "timestamp" in parsed


class _FakeCursor:
    def __init__(self, responses=None, rowcount=1):
        self.responses = list(responses or [])
        self.queries = []
        self.rowcount = rowcount

    def execute(self, sql, params=None):
        self.queries.append((sql, params))

    def fetchone(self):
        return self.responses.pop(0) if self.responses else None


class _FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def test_create_order_prevents_overselling_and_decrements_stock(monkeypatch):
    # Case 1: insufficient stock -> raises ValueError & rolls back
    cur1 = _FakeCursor(responses=[{"name": "Atta 5kg", "is_visible": True, "in_stock": True, "stock_qty": 1}])
    conn1 = _FakeConn(cur1)
    monkeypatch.setattr(db_mod, "get_connection", lambda: conn1)
    monkeypatch.setattr(db_mod, "release_connection", lambda c: None)

    with pytest.raises(ValueError):
        db_mod.create_order("9999999999", [{"product_id": 1, "name": "Atta 5kg", "price": 250, "quantity": 2}], 500)
    assert conn1.rolled_back is True
    assert conn1.committed is False

    # Case 2: exact stock -> decrements to 0 and sets in_stock=False
    cur2 = _FakeCursor(responses=[
        {"name": "Atta 5kg", "is_visible": True, "in_stock": True, "stock_qty": 2},
        {"value": 555},
    ])
    conn2 = _FakeConn(cur2)
    monkeypatch.setattr(db_mod, "get_connection", lambda: conn2)
    token, otp = db_mod.create_order(
        "9999999999",
        [{"product_id": 1, "name": "Atta 5kg", "price": 250, "quantity": 2}],
        500,
        delivery_type="delivery",
        payment_method="cod",
    )
    assert token == "555"
    assert otp is not None and len(otp) == 4
    assert conn2.committed is True
    assert any("UPDATE products SET stock_qty = %s, in_stock = %s" in q and p == (0, False, 1) for q, p in cur2.queries)


def test_create_order_idempotency_returns_existing(monkeypatch):
    cur = _FakeCursor(responses=[{"token": "901", "delivery_otp": "4321", "total": 100, "status": "Processing"}])
    conn = _FakeConn(cur)
    monkeypatch.setattr(db_mod, "get_connection", lambda: conn)
    monkeypatch.setattr(db_mod, "release_connection", lambda c: None)
    token, otp = db_mod.create_order(
        "9999999999",
        [{"product_id": 1, "name": "Salt", "price": 25, "quantity": 1}],
        25,
        idempotency_key="req-abc-123",
    )
    assert token == "901"
    assert otp == "4321"
    assert not any("INSERT INTO orders" in q for q, _ in cur.queries)


def test_payment_ref_states_and_confirm_payment_guards(monkeypatch):
    # Locked when order already paid/rejected (rowcount=0)
    cur_locked = _FakeCursor(rowcount=0)
    conn_locked = _FakeConn(cur_locked)
    monkeypatch.setattr(db_mod, "get_connection", lambda: conn_locked)
    monkeypatch.setattr(db_mod, "release_connection", lambda c: None)
    assert db_mod.update_order_payment_ref("101", "123456789012") == "locked"

    # Duplicate UTR raises UniqueViolation -> returns 'duplicate'
    class _DupCursor(_FakeCursor):
        def execute(self, sql, params=None):
            raise psycopg2.errors.UniqueViolation("duplicate key")

    conn_dup = _FakeConn(_DupCursor())
    monkeypatch.setattr(db_mod, "get_connection", lambda: conn_dup)
    assert db_mod.update_order_payment_ref("102", "123456789012") == "duplicate"
    assert conn_dup.rolled_back is True

    # Confirm payment rejects COD orders
    cur_cod = _FakeCursor(responses=[{"delivery_type": "delivery", "payment_method": "cod", "payment_status": "cod", "status": "Processing"}])
    conn_cod = _FakeConn(cur_cod)
    monkeypatch.setattr(db_mod, "get_connection", lambda: conn_cod)
    ok, otp = db_mod.confirm_payment_and_generate_otp("103")
    assert ok is False and otp is None

    # Confirm payment succeeds for pending UPI delivery order
    cur_upi = _FakeCursor(responses=[{"delivery_type": "delivery", "payment_method": "upi", "payment_status": "pending", "status": "Processing"}], rowcount=1)
    conn_upi = _FakeConn(cur_upi)
    monkeypatch.setattr(db_mod, "get_connection", lambda: conn_upi)
    ok, otp = db_mod.confirm_payment_and_generate_otp("104")
    assert ok is True and otp is not None and len(otp) == 4
    assert conn_upi.committed is True
