import os
import tempfile
import unittest

from app.adapters.mock_wallet import MockWallet
from app.adapters.sqlite_repositories import SqliteMerchantRepository, SqlitePaymentRepository
from app.domain.errors import (AuthenticationError, CustomerNotFound, IdempotencyConflict,
                               MerchantDataUnavailable, ValidationError)
from app.domain.models import InvalidTransition, Payment, PaymentRequest, PaymentStatus as S
from app.services.components import (BalanceChecker, CustomerVerifier, FixedFeePolicy,
                                     MerchantAuthenticator)
from app.services.payment_service import PaymentService


class FakeMerchantData:
    """Test double for CustomerDataProvider."""
    def __init__(self):
        self.calls, self.fail_times, self.unknown, self.active = 0, 0, set(), True

    def fetch(self, merchant, customer_id):
        self.calls += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise MerchantDataUnavailable("down")
        if customer_id in self.unknown:
            raise CustomerNotFound("unknown")
        return {"customer_id": customer_id, "active": self.active}


class Base(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.wallet = MockWallet({"alice": 100_000, "poor": 10}, fee=0)
        self.data = FakeMerchantData()
        self.auth = MerchantAuthenticator(SqliteMerchantRepository(self.db))
        self.merchant, self.key = self.auth.register("ABC", "http://abc.test", "bc1qmerchant")
        self.build(required_confirmations=1)

    def build(self, required_confirmations):
        self.svc = PaymentService(
            SqlitePaymentRepository(self.db), CustomerVerifier(self.wallet), self.data,
            BalanceChecker(self.wallet, FixedFeePolicy(0)), self.wallet,
            required_confirmations=required_confirmations, sleep=lambda s: None)

    def tearDown(self):
        os.unlink(self.db)

    def pay(self, customer="alice", amount=30_000, key="idem-key-0001", currency="BTC"):
        return self.svc.create_payment(self.merchant, PaymentRequest(customer, amount, currency, key))


class PaymentFlow(Base):
    def test_success_moves_money_and_waits_for_confirmation(self):
        self.wallet.auto = 0
        p, created = self.pay()
        self.assertTrue(created)
        self.assertEqual(p.status, S.PENDING_CONFIRMATION)
        self.assertEqual(self.wallet.balances["alice"], 70_000)
        self.assertEqual(self.wallet.destinations["bc1qmerchant"], 30_000)
        self.wallet.confirm(p.tx_id)
        self.assertEqual(self.svc.get_payment(self.merchant, p.id).status, S.COMPLETED)

    def test_completed_immediately_when_confirmed(self):
        p, _ = self.pay()
        self.assertEqual(p.status, S.COMPLETED)

    def test_zero_confirmations_required(self):
        self.build(required_confirmations=0)
        self.wallet.auto = 0
        self.assertEqual(self.pay()[0].status, S.COMPLETED)

    def test_wallet_not_found_is_rejected(self):
        p, _ = self.pay(customer="ghost")
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "WALLET_NOT_FOUND"))
        self.assertEqual(self.data.calls, 0)  # merchant not even called

    def test_unknown_customer_at_merchant_is_rejected(self):
        self.data.unknown.add("alice")
        p, _ = self.pay()
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "CUSTOMER_NOT_FOUND"))

    def test_inactive_customer_is_rejected(self):
        self.data.active = False
        self.assertEqual(self.pay()[0].failure_code, "CUSTOMER_INACTIVE")

    def test_insufficient_funds_is_rejected_and_nothing_moves(self):
        p, _ = self.pay(customer="poor", amount=500)
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "INSUFFICIENT_FUNDS"))
        self.assertEqual(self.wallet.balances["poor"], 10)

    def test_merchant_down_retries_then_recovers(self):
        self.data.fail_times = 2
        self.assertEqual(self.pay()[0].status, S.COMPLETED)
        self.assertEqual(self.data.calls, 3)

    def test_merchant_down_fails_after_retries(self):
        self.data.fail_times = 99
        p, _ = self.pay()
        self.assertEqual((p.status, p.failure_code), (S.FAILED, "MERCHANT_DATA_UNAVAILABLE"))
        self.assertEqual(self.wallet.balances["alice"], 100_000)

    def test_idempotency_charges_once(self):
        first, c1 = self.pay()
        second, c2 = self.pay()
        self.assertEqual((c1, c2), (True, False))
        self.assertEqual(first.id, second.id)
        self.assertEqual(self.wallet.balances["alice"], 70_000)

    def test_idempotency_key_reuse_with_other_amount_conflicts(self):
        self.pay()
        with self.assertRaises(IdempotencyConflict):
            self.pay(amount=1)

    def test_validation(self):
        for kw in ({"amount": 0}, {"amount": -5}, {"currency": "DOGE"}):
            with self.assertRaises(ValidationError):
                self.pay(**kw)

    def test_other_merchant_cannot_read_payment(self):
        p, _ = self.pay()
        other, _ = self.auth.register("XYZ", "http://xyz.test", "bc1qother")
        with self.assertRaises(Exception) as ctx:
            self.svc.get_payment(other, p.id)
        self.assertEqual(ctx.exception.code, "PAYMENT_NOT_FOUND")


class StateMachine(unittest.TestCase):
    def test_illegal_transition_refused(self):
        p = Payment.new("m", PaymentRequest("c", 1, "BTC", "idem-key-0001"))
        with self.assertRaises(InvalidTransition):
            p.transition(S.COMPLETED)

    def test_terminal_states_are_final(self):
        p = Payment.new("m", PaymentRequest("c", 1, "BTC", "idem-key-0001"))
        p.transition(S.REJECTED)
        with self.assertRaises(InvalidTransition):
            p.transition(S.CUSTOMER_VERIFIED)


class Auth(Base):
    def test_valid_and_invalid_keys(self):
        self.assertEqual(self.auth.authenticate(self.key).id, self.merchant.id)
        for bad in (None, "", "wrong"):
            with self.assertRaises(AuthenticationError):
                self.auth.authenticate(bad)


class WalletContract:
    """Run these against EVERY WalletGateway adapter (Liskov). Subclass and set self.wallet."""
    def test_lookup_balance_transfer(self):
        self.assertTrue(self.wallet.wallet_exists("alice"))
        self.assertFalse(self.wallet.wallet_exists("nobody"))
        before = self.wallet.get_balance("alice")
        tx = self.wallet.transfer("alice", "dest", 1_000)
        self.assertLess(self.wallet.get_balance("alice"), before)
        self.assertGreaterEqual(self.wallet.get_confirmations("alice", tx), 0)


class MockWalletContract(WalletContract, unittest.TestCase):
    def setUp(self):
        self.wallet = MockWallet({"alice": 50_000})


if __name__ == "__main__":
    unittest.main()
