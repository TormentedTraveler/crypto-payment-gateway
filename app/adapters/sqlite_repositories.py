"""SQLite persistence (swap for PostgreSQL by writing another adapter with the same methods)."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Optional

from app.domain.errors import DuplicatePayment
from app.domain.models import Merchant, Payment, PaymentStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants (
  id TEXT PRIMARY KEY, name TEXT, api_key_hash TEXT UNIQUE, callback_url TEXT,
  payout_address TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS payments (
  id TEXT PRIMARY KEY, merchant_id TEXT, customer_id TEXT, amount INTEGER, currency TEXT,
  description TEXT, idempotency_key TEXT, status TEXT, tx_id TEXT, failure_code TEXT,
  failure_message TEXT, created_at TEXT, updated_at TEXT,
  UNIQUE (merchant_id, idempotency_key));
"""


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
                c.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", self._row(p))
        except sqlite3.IntegrityError:
            raise DuplicatePayment()

    def update(self, p: Payment) -> None:
        with self._conn() as c:
            c.execute("UPDATE payments SET status=?, tx_id=?, failure_code=?, failure_message=?, "
                      "updated_at=? WHERE id=?",
                      (p.status.value, p.tx_id, p.failure_code, p.failure_message, p.updated_at, p.id))

    def get(self, payment_id: str) -> Optional[Payment]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
        return self._payment(r)

    def get_by_idempotency(self, merchant_id: str, key: str) -> Optional[Payment]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM payments WHERE merchant_id=? AND idempotency_key=?",
                          (merchant_id, key)).fetchone()
        return self._payment(r)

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
            c.execute("INSERT INTO merchants VALUES (?,?,?,?,?,?)",
                      (m.id, m.name, m.api_key_hash, m.callback_url, m.payout_address, int(m.active)))

    def get_by_key_hash(self, key_hash: str) -> Optional[Merchant]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM merchants WHERE api_key_hash=?", (key_hash,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["active"] = bool(d["active"])
        return Merchant(**d)
