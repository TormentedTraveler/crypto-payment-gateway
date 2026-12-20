"""SQLite persistence (swap for PostgreSQL by writing another adapter with the same methods)."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import List, Optional

from app.domain.errors import DuplicateCustomer, DuplicatePayment
from app.domain.models import Customer, Merchant, Payment, PaymentStatus

# callback_url is a leftover of the removed merchant-callback flow; kept so old databases still work.
SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants (
  id TEXT PRIMARY KEY, name TEXT, api_key_hash TEXT UNIQUE, callback_url TEXT DEFAULT '',
  payout_address TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS payments (
  id TEXT PRIMARY KEY, merchant_id TEXT, customer_id TEXT, amount INTEGER, currency TEXT,
  description TEXT, idempotency_key TEXT, status TEXT, tx_id TEXT, failure_code TEXT,
  failure_message TEXT, created_at TEXT, updated_at TEXT,
  UNIQUE (merchant_id, idempotency_key));
CREATE INDEX IF NOT EXISTS payments_merchant_idx ON payments (merchant_id);
CREATE TABLE IF NOT EXISTS customers (
  id TEXT PRIMARY KEY, merchant_id TEXT NOT NULL, name TEXT NOT NULL, email TEXT DEFAULT '',
  active INTEGER DEFAULT 1, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS customers_merchant_idx ON customers (merchant_id);
"""

PAYMENT_COLS = ("id, merchant_id, customer_id, amount, currency, description, idempotency_key, "
                "status, tx_id, failure_code, failure_message, created_at, updated_at")
MERCHANT_COLS = "id, name, api_key_hash, payout_address, active"
CUSTOMER_COLS = "id, merchant_id, name, email, active, created_at"


class _Base:
    def __init__(self, path: str):
        self.path = path
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        """Commit/rollback AND close, so the file is never left locked (matters on Windows)."""
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()


class SqlitePaymentRepository(_Base):
    def add(self, p: Payment) -> None:
        try:
            with self._conn() as c:
                c.execute(f"INSERT INTO payments ({PAYMENT_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          self._row(p))
        except sqlite3.IntegrityError:
            raise DuplicatePayment()

    def update(self, p: Payment) -> None:
        with self._conn() as c:
            c.execute("UPDATE payments SET status=?, tx_id=?, failure_code=?, failure_message=?, "
                      "updated_at=? WHERE id=?",
                      (p.status.value, p.tx_id, p.failure_code, p.failure_message, p.updated_at, p.id))

    def get(self, payment_id: str) -> Optional[Payment]:
        with self._conn() as c:
            r = c.execute(f"SELECT {PAYMENT_COLS} FROM payments WHERE id=?", (payment_id,)).fetchone()
        return self._payment(r)

    def get_by_idempotency(self, merchant_id: str, key: str) -> Optional[Payment]:
        with self._conn() as c:
            r = c.execute(f"SELECT {PAYMENT_COLS} FROM payments WHERE merchant_id=? AND idempotency_key=?",
                          (merchant_id, key)).fetchone()
        return self._payment(r)

    def list_by_merchant(self, merchant_id: str, limit: int = 50) -> List[Payment]:
        with self._conn() as c:
            rows = c.execute(f"SELECT {PAYMENT_COLS} FROM payments WHERE merchant_id=? "
                             "ORDER BY created_at DESC, rowid DESC LIMIT ?", (merchant_id, limit)).fetchall()
        return [self._payment(r) for r in rows]

    @staticmethod
    def _row(p: Payment):
        return (p.id, p.merchant_id, p.customer_id, p.amount, p.currency, p.description,
                p.idempotency_key, p.status.value, p.tx_id, p.failure_code, p.failure_message,
                p.created_at, p.updated_at)

    @staticmethod
    def _payment(r) -> Optional[Payment]:
        if r is None:
            return None
        d = dict(r)
        d["status"] = PaymentStatus(d["status"])
        return Payment(**d)


class SqliteMerchantRepository(_Base):
    def add(self, m: Merchant) -> None:
        with self._conn() as c:
            c.execute(f"INSERT INTO merchants ({MERCHANT_COLS}) VALUES (?,?,?,?,?)",
                      (m.id, m.name, m.api_key_hash, m.payout_address, int(m.active)))

    def get_by_key_hash(self, key_hash: str) -> Optional[Merchant]:
        with self._conn() as c:
            r = c.execute(f"SELECT {MERCHANT_COLS} FROM merchants WHERE api_key_hash=?",
                          (key_hash,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["active"] = bool(d["active"])
        return Merchant(**d)


class SqliteCustomerRepository(_Base):
    def add(self, cu: Customer) -> None:
        try:
            with self._conn() as c:
                c.execute(f"INSERT INTO customers ({CUSTOMER_COLS}) VALUES (?,?,?,?,?,?)",
                          (cu.id, cu.merchant_id, cu.name, cu.email, int(cu.active), cu.created_at))
        except sqlite3.IntegrityError:
            raise DuplicateCustomer()

    def get(self, customer_id: str) -> Optional[Customer]:
        with self._conn() as c:
            r = c.execute(f"SELECT {CUSTOMER_COLS} FROM customers WHERE id=?", (customer_id,)).fetchone()
        return self._customer(r)

    def update(self, cu: Customer) -> None:
        with self._conn() as c:
            c.execute("UPDATE customers SET name=?, email=?, active=? WHERE id=?",
                      (cu.name, cu.email, int(cu.active), cu.id))

    def list_by_merchant(self, merchant_id: str) -> List[Customer]:
        with self._conn() as c:
            rows = c.execute(f"SELECT {CUSTOMER_COLS} FROM customers WHERE merchant_id=? "
                             "ORDER BY created_at, rowid", (merchant_id,)).fetchall()
        return [self._customer(r) for r in rows]

    def list_all(self) -> List[Customer]:
        with self._conn() as c:
            rows = c.execute(f"SELECT {CUSTOMER_COLS} FROM customers").fetchall()
        return [self._customer(r) for r in rows]

    @staticmethod
    def _customer(r) -> Optional[Customer]:
        if r is None:
            return None
        d = dict(r)
        d["active"] = bool(d["active"])
        return Customer(**d)
