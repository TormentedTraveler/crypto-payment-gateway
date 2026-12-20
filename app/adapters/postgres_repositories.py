"""PostgreSQL persistence (psycopg 3). Same methods as the SQLite adapters, so they are interchangeable."""
from __future__ import annotations

from typing import List, Optional

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from app.domain.errors import DuplicateCustomer, DuplicatePayment
from app.domain.models import Customer, Merchant, Payment, PaymentStatus

# Every statement is idempotent, so it also upgrades a database made by an older version.
# callback_url is a leftover of the removed merchant-callback flow; kept so old rows still load.
SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  api_key_hash TEXT NOT NULL UNIQUE,
  callback_url TEXT NOT NULL DEFAULT '',
  payout_address TEXT NOT NULL,
  active BOOLEAN NOT NULL DEFAULT TRUE);
ALTER TABLE merchants ALTER COLUMN callback_url SET DEFAULT '';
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
ALTER TABLE payments ADD COLUMN IF NOT EXISTS seq BIGSERIAL;
CREATE INDEX IF NOT EXISTS payments_customer_idx ON payments (customer_id);
CREATE INDEX IF NOT EXISTS payments_merchant_idx ON payments (merchant_id, seq);
CREATE TABLE IF NOT EXISTS customers (
  id TEXT PRIMARY KEY,
  merchant_id TEXT NOT NULL REFERENCES merchants(id),
  name TEXT NOT NULL,
  email TEXT NOT NULL DEFAULT '',
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TEXT NOT NULL,
  seq BIGSERIAL);
CREATE INDEX IF NOT EXISTS customers_merchant_idx ON customers (merchant_id, seq);
"""

PAYMENT_COLS = ("id, merchant_id, customer_id, amount, currency, description, idempotency_key, "
                "status, tx_id, failure_code, failure_message, created_at, updated_at")
MERCHANT_COLS = "id, name, api_key_hash, payout_address, active"
CUSTOMER_COLS = "id, merchant_id, name, email, active, created_at"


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
                    f"INSERT INTO payments ({PAYMENT_COLS}) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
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
            r = c.execute(f"SELECT {PAYMENT_COLS} FROM payments WHERE id=%s", (payment_id,)).fetchone()
        return self._payment(r)

    def get_by_idempotency(self, merchant_id: str, key: str) -> Optional[Payment]:
        with self._conn() as c:
            r = c.execute(f"SELECT {PAYMENT_COLS} FROM payments WHERE merchant_id=%s AND idempotency_key=%s",
                          (merchant_id, key)).fetchone()
        return self._payment(r)

    def list_by_merchant(self, merchant_id: str, limit: int = 50) -> List[Payment]:
        with self._conn() as c:
            rows = c.execute(f"SELECT {PAYMENT_COLS} FROM payments WHERE merchant_id=%s "
                             "ORDER BY seq DESC LIMIT %s", (merchant_id, limit)).fetchall()
        return [self._payment(r) for r in rows]

    @staticmethod
    def _payment(r) -> Optional[Payment]:
        if r is None:
            return None
        r["status"] = PaymentStatus(r["status"])
        return Payment(**r)


class PostgresMerchantRepository(_Base):
    def add(self, m: Merchant) -> None:
        with self._conn() as c:
            c.execute(f"INSERT INTO merchants ({MERCHANT_COLS}) VALUES (%s,%s,%s,%s,%s)",
                      (m.id, m.name, m.api_key_hash, m.payout_address, m.active))

    def get_by_key_hash(self, key_hash: str) -> Optional[Merchant]:
        with self._conn() as c:
            r = c.execute(f"SELECT {MERCHANT_COLS} FROM merchants WHERE api_key_hash=%s",
                          (key_hash,)).fetchone()
        return Merchant(**r) if r else None


class PostgresCustomerRepository(_Base):
    def add(self, cu: Customer) -> None:
        try:
            with self._conn() as c:
                c.execute(f"INSERT INTO customers ({CUSTOMER_COLS}) VALUES (%s,%s,%s,%s,%s,%s)",
                          (cu.id, cu.merchant_id, cu.name, cu.email, cu.active, cu.created_at))
        except UniqueViolation:
            raise DuplicateCustomer()

    def get(self, customer_id: str) -> Optional[Customer]:
        with self._conn() as c:
            r = c.execute(f"SELECT {CUSTOMER_COLS} FROM customers WHERE id=%s", (customer_id,)).fetchone()
        return Customer(**r) if r else None

    def update(self, cu: Customer) -> None:
        with self._conn() as c:
            c.execute("UPDATE customers SET name=%s, email=%s, active=%s WHERE id=%s",
                      (cu.name, cu.email, cu.active, cu.id))

    def list_by_merchant(self, merchant_id: str) -> List[Customer]:
        with self._conn() as c:
            rows = c.execute(f"SELECT {CUSTOMER_COLS} FROM customers WHERE merchant_id=%s ORDER BY seq",
                             (merchant_id,)).fetchall()
        return [Customer(**r) for r in rows]

    def list_all(self) -> List[Customer]:
        with self._conn() as c:
            rows = c.execute(f"SELECT {CUSTOMER_COLS} FROM customers").fetchall()
        return [Customer(**r) for r in rows]
