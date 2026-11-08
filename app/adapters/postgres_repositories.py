"""PostgreSQL persistence (psycopg 3). Same methods as the SQLite adapters, so they are interchangeable."""
from __future__ import annotations

from typing import Optional

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from app.domain.errors import DuplicatePayment
from app.domain.models import Merchant, Payment, PaymentStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  api_key_hash TEXT NOT NULL UNIQUE,
  callback_url TEXT NOT NULL,
  payout_address TEXT NOT NULL,
  active BOOLEAN NOT NULL DEFAULT TRUE);
CREATE TABLE IF NOT EXISTS payments (
  id TEXT PRIMARY KEY,
  merchant_id TEXT NOT NULL REFERENCES merchants(id),
  customer_id TEXT NOT NULL,
  amount BIGINT NOT NULL CHECK (amount > 0),
  currency TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  idempotency_key TEXT NOT NULL,
  status TEXT NOT NULL,
  tx_id TEXT,
  failure_code TEXT,
  failure_message TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (merchant_id, idempotency_key));
CREATE INDEX IF NOT EXISTS payments_customer_idx ON payments (customer_id);
"""


class _Base:
    def __init__(self, dsn: str):
        self.dsn = dsn
        with self._conn() as c:
            c.execute(SCHEMA)

    def _conn(self) -> psycopg.Connection:
        # used as `with`: commits on success, rolls back on error, always closes
        return psycopg.connect(self.dsn, row_factory=dict_row)


class PostgresPaymentRepository(_Base):
    def add(self, p: Payment) -> None:
        try:
            with self._conn() as c:
                c.execute(
                    "INSERT INTO payments (id, merchant_id, customer_id, amount, currency, description,"
                    " idempotency_key, status, tx_id, failure_code, failure_message, created_at, updated_at)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (p.id, p.merchant_id, p.customer_id, p.amount, p.currency, p.description,
                     p.idempotency_key, p.status.value, p.tx_id, p.failure_code, p.failure_message,
                     p.created_at, p.updated_at))
        except UniqueViolation:
            raise DuplicatePayment()

    def update(self, p: Payment) -> None:
        with self._conn() as c:
            c.execute("UPDATE payments SET status=%s, tx_id=%s, failure_code=%s, failure_message=%s,"
                      " updated_at=%s WHERE id=%s",
                      (p.status.value, p.tx_id, p.failure_code, p.failure_message, p.updated_at, p.id))

    def get(self, payment_id: str) -> Optional[Payment]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM payments WHERE id=%s", (payment_id,)).fetchone()
        return self._payment(r)

    def get_by_idempotency(self, merchant_id: str, key: str) -> Optional[Payment]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM payments WHERE merchant_id=%s AND idempotency_key=%s",
                          (merchant_id, key)).fetchone()
        return self._payment(r)

    @staticmethod
    def _payment(r) -> Optional[Payment]:
        if r is None:
            return None
        r["status"] = PaymentStatus(r["status"])
        return Payment(**r)


class PostgresMerchantRepository(_Base):
    def add(self, m: Merchant) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO merchants (id, name, api_key_hash, callback_url, payout_address, active)"
                      " VALUES (%s,%s,%s,%s,%s,%s)",
                      (m.id, m.name, m.api_key_hash, m.callback_url, m.payout_address, m.active))

    def get_by_key_hash(self, key_hash: str) -> Optional[Merchant]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM merchants WHERE api_key_hash=%s", (key_hash,)).fetchone()
        return Merchant(**r) if r else None
