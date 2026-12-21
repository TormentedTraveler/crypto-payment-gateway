"""Repository contract: the SAME tests run against every storage adapter (Liskov)."""
import os
import tempfile
import unittest
import uuid

from app.adapters.sqlite_repositories import (SqliteCustomerRepository, SqliteMerchantRepository,
                                              SqlitePaymentRepository, SqliteSessionRepository)
from app.domain.errors import DuplicateCustomer, DuplicatePayment
from app.domain.models import Customer, Merchant, Payment, PaymentRequest, PaymentStatus as S


class RepositoryContract:
    def make_repos(self):  # -> (payment_repo, merchant_repo, customer_repo, session_repo)
        raise NotImplementedError

    def setUp(self):
        self.payments, self.merchants, self.customers, self.sessions = self.make_repos()
        self.merchant = Merchant(str(uuid.uuid4()), "ABC", uuid.uuid4().hex, "bc1q", True)
        self.merchants.add(self.merchant)

    def new_payment(self, key=None):
        return Payment.new(self.merchant.id,
                           PaymentRequest("alice", 1000, "BTC", key or uuid.uuid4().hex))

    def test_merchant_account_fields_and_update(self):
        email = f"{uuid.uuid4().hex[:10]}@example.com"
        m = Merchant(str(uuid.uuid4()), "Acc", uuid.uuid4().hex, "bc1q", True, email, "scrypt$hash")
        self.merchants.add(m)
        self.assertEqual(self.merchants.get_by_email(email).id, m.id)
        self.assertEqual(self.merchants.get(m.id).password_hash, "scrypt$hash")
        m.api_key_hash = uuid.uuid4().hex
        self.merchants.update(m)
        self.assertEqual(self.merchants.get_by_key_hash(m.api_key_hash).id, m.id)
        from app.domain.errors import DuplicateEmail
        with self.assertRaises(DuplicateEmail):
            self.merchants.add(Merchant(str(uuid.uuid4()), "Dup", uuid.uuid4().hex, "bc1q", True, email))
        self.assertIsNone(self.merchants.get_by_email("nobody-" + email))

    def test_merchants_without_email_do_not_collide(self):
        for _ in range(2):
            self.merchants.add(Merchant(str(uuid.uuid4()), "NoMail", uuid.uuid4().hex, "bc1q"))

    def test_sessions(self):
        from app.domain.models import Session
        token = uuid.uuid4().hex
        self.sessions.add(Session(token, self.merchant.id, 100))
        self.assertEqual(self.sessions.get(token).merchant_id, self.merchant.id)
        self.sessions.delete_expired(50)
        self.assertIsNotNone(self.sessions.get(token))
        self.sessions.delete_expired(100)
        self.assertIsNone(self.sessions.get(token))
        self.sessions.add(Session(token, self.merchant.id, 100))
        self.sessions.delete(token)
        self.assertIsNone(self.sessions.get(token))

    def test_merchant_lookup(self):
        m = self.merchants.get_by_key_hash(self.merchant.api_key_hash)
        self.assertEqual((m.id, m.active), (self.merchant.id, True))
        self.assertIsNone(self.merchants.get_by_key_hash("nope"))

    def test_payment_roundtrip_and_update(self):
        p = self.new_payment()
        self.payments.add(p)
        p.transition(S.CUSTOMER_VERIFIED)
        p.tx_id = "tx1"
        self.payments.update(p)
        got = self.payments.get(p.id)
        self.assertEqual((got.status, got.tx_id, got.amount), (S.CUSTOMER_VERIFIED, "tx1", 1000))
        self.assertIsNone(self.payments.get("missing"))

    def test_idempotency_lookup_and_duplicate(self):
        p = self.new_payment("same-key-0001-" + uuid.uuid4().hex)
        self.payments.add(p)
        self.assertEqual(self.payments.get_by_idempotency(self.merchant.id, p.idempotency_key).id, p.id)
        dup = self.new_payment(p.idempotency_key)
        with self.assertRaises(DuplicatePayment):
            self.payments.add(dup)

    def test_list_payments_newest_first(self):
        first, second = self.new_payment(), self.new_payment()
        self.payments.add(first)
        self.payments.add(second)
        ids = [p.id for p in self.payments.list_by_merchant(self.merchant.id)]
        self.assertEqual(ids[:2], [second.id, first.id])
        self.assertEqual(len(self.payments.list_by_merchant(self.merchant.id, limit=1)), 1)

    def test_customer_roundtrip_update_and_listing(self):
        cid = "cust-" + uuid.uuid4().hex[:12]
        self.customers.add(Customer(cid, self.merchant.id, "Alice", "a@example.com"))
        got = self.customers.get(cid)
        self.assertEqual((got.name, got.email, got.active), ("Alice", "a@example.com", True))
        got.active = False
        self.customers.update(got)
        self.assertFalse(self.customers.get(cid).active)
        self.assertIn(cid, [c.id for c in self.customers.list_by_merchant(self.merchant.id)])
        self.assertIn(cid, [c.id for c in self.customers.list_all()])
        self.assertIsNone(self.customers.get("missing-" + cid))
        with self.assertRaises(DuplicateCustomer):
            self.customers.add(Customer(cid, self.merchant.id, "Again"))


class SqliteRepositoryTest(RepositoryContract, unittest.TestCase):
    def make_repos(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.addCleanup(os.unlink, self.path)
        return (SqlitePaymentRepository(self.path), SqliteMerchantRepository(self.path),
                SqliteCustomerRepository(self.path), SqliteSessionRepository(self.path))


class SqliteLegacyDatabaseTest(unittest.TestCase):
    """A database created by the old version (merchant callback_url, no customers table) still works."""
    def test_old_schema_is_upgraded(self):
        import sqlite3
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.addCleanup(os.unlink, path)
        c = sqlite3.connect(path)
        c.executescript("""
            CREATE TABLE merchants (id TEXT PRIMARY KEY, name TEXT, api_key_hash TEXT UNIQUE,
              callback_url TEXT, payout_address TEXT, active INTEGER DEFAULT 1);
            INSERT INTO merchants VALUES ('m1', 'Old', 'hash1', 'http://old', 'bc1qold', 1);""")
        c.commit()
        c.close()
        merchants = SqliteMerchantRepository(path)
        self.assertEqual(merchants.get_by_key_hash("hash1").payout_address, "bc1qold")
        merchants.add(Merchant("m2", "New", "hash2", "bc1qnew"))
        SqliteCustomerRepository(path).add(Customer("c1", "m2", "Cust"))


DSN = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(DSN, "set TEST_DATABASE_URL to test PostgreSQL")
class PostgresRepositoryTest(RepositoryContract, unittest.TestCase):
    def make_repos(self):
        from app.adapters.postgres_repositories import (PostgresMerchantRepository,
                                                        PostgresPaymentRepository)
        from app.adapters.postgres_repositories import (PostgresCustomerRepository,
                                                        PostgresSessionRepository)
        return (PostgresPaymentRepository(DSN), PostgresMerchantRepository(DSN),
                PostgresCustomerRepository(DSN), PostgresSessionRepository(DSN))


if __name__ == "__main__":
    unittest.main()
