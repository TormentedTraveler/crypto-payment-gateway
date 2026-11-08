"""Repository contract: the SAME tests run against every storage adapter (Liskov)."""
import os
import tempfile
import unittest
import uuid

from app.adapters.sqlite_repositories import SqliteMerchantRepository, SqlitePaymentRepository
from app.domain.errors import DuplicatePayment
from app.domain.models import Merchant, Payment, PaymentRequest, PaymentStatus as S


class RepositoryContract:
    def make_repos(self):  # -> (payment_repo, merchant_repo)
        raise NotImplementedError

    def setUp(self):
        self.payments, self.merchants = self.make_repos()
        self.merchant = Merchant(str(uuid.uuid4()), "ABC", uuid.uuid4().hex, "http://abc", "bc1q", True)
        self.merchants.add(self.merchant)

    def new_payment(self, key=None):
        return Payment.new(self.merchant.id,
                           PaymentRequest("alice", 1000, "BTC", key or uuid.uuid4().hex))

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


class SqliteRepositoryTest(RepositoryContract, unittest.TestCase):
    def make_repos(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.addCleanup(os.unlink, self.path)
        return SqlitePaymentRepository(self.path), SqliteMerchantRepository(self.path)


DSN = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(DSN, "set TEST_DATABASE_URL to test PostgreSQL")
class PostgresRepositoryTest(RepositoryContract, unittest.TestCase):
    def make_repos(self):
        from app.adapters.postgres_repositories import (PostgresMerchantRepository,
                                                        PostgresPaymentRepository)
        return PostgresPaymentRepository(DSN), PostgresMerchantRepository(DSN)


if __name__ == "__main__":
    unittest.main()
