import os
import tempfile
import unittest

from app.adapters.mock_wallet import MockWallet
from app.adapters.sqlite_repositories import (SqliteCustomerRepository, SqliteMerchantRepository,
                                              SqlitePaymentRepository)
from app.domain.errors import (AuthenticationError, CustomerAlreadyExists, CustomerNotFound,
                               FeatureDisabled, IdempotencyConflict, TransferFailed, ValidationError,
                               WalletUnavailable)
from app.domain.models import InvalidTransition, Payment, PaymentRequest, PaymentStatus as S
from app.services.components import (BalanceChecker, CustomerRegistry, CustomerVerifier,
                                     FaucetService, FixedFeePolicy, MerchantAuthenticator)
from app.services.payment_service import PaymentService


class Base(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.wallet = MockWallet(fee=0)
        self.auth = MerchantAuthenticator(SqliteMerchantRepository(self.db), self.wallet)
        self.customers = CustomerRegistry(SqliteCustomerRepository(self.db), self.wallet)
        self.merchant, self.key = self.auth.register("ABC", "bc1qmerchant")
        self.customers.create(self.merchant, "alice", "Alice")
        self.customers.create(self.merchant, "poor", "Poor Pete")
        self.wallet.fund("alice", 100_000)
        self.wallet.fund("poor", 10)
        self.build(required_confirmations=1)

    def build(self, required_confirmations, fee=0):
        self.svc = PaymentService(
            SqlitePaymentRepository(self.db), CustomerVerifier(self.customers, self.wallet),
            BalanceChecker(self.wallet, FixedFeePolicy(fee)), self.wallet,
            required_confirmations=required_confirmations)

    def tearDown(self):
        os.unlink(self.db)

    def pay(self, customer="alice", amount=30_000, key="idem-key-0001", currency="BTC", merchant=None):
        return self.svc.create_payment(merchant or self.merchant,
                                       PaymentRequest(customer, amount, currency, key))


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

    def test_unknown_customer_is_rejected(self):
        p, _ = self.pay(customer="ghost")
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "CUSTOMER_NOT_FOUND"))

    def test_customer_of_another_merchant_is_rejected(self):
        other, _ = self.auth.register("XYZ", "bc1qother")
        p, _ = self.pay(merchant=other)
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "CUSTOMER_NOT_FOUND"))
        self.assertEqual(self.wallet.balances["alice"], 100_000)

    def test_customer_without_wallet_is_rejected(self):
        del self.wallet.balances["alice"]  # e.g. wallet removed from the node
        p, _ = self.pay()
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "WALLET_NOT_FOUND"))

    def test_inactive_customer_is_rejected_and_nothing_moves(self):
        self.customers.set_active(self.merchant, "alice", False)
        p, _ = self.pay()
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "CUSTOMER_INACTIVE"))
        self.assertEqual(self.wallet.balances["alice"], 100_000)

    def test_insufficient_funds_is_rejected_and_nothing_moves(self):
        p, _ = self.pay(customer="poor", amount=500)
        self.assertEqual((p.status, p.failure_code), (S.REJECTED, "INSUFFICIENT_FUNDS"))
        self.assertEqual(self.wallet.balances["poor"], 10)

    def test_fee_reserve_counts_towards_required_balance(self):
        self.build(required_confirmations=1, fee=1_000)
        p, _ = self.pay(amount=99_500)
        self.assertEqual(p.failure_code, "INSUFFICIENT_FUNDS")

    def test_exact_balance_is_enough(self):
        self.assertEqual(self.pay(amount=100_000)[0].status, S.COMPLETED)
        self.assertEqual(self.wallet.balances["alice"], 0)

    def test_wallet_down_during_transfer_fails(self):
        def broken(*a):
            raise TransferFailed("node said no")
        self.wallet.transfer = broken
        p, _ = self.pay()
        self.assertEqual((p.status, p.failure_code), (S.FAILED, "TRANSFER_FAILED"))

    def test_wallet_unreachable_on_balance_fails(self):
        def down(*a):
            raise WalletUnavailable("unreachable")
        self.wallet.get_balance = down
        p, _ = self.pay()
        self.assertEqual((p.status, p.failure_code), (S.FAILED, "WALLET_UNAVAILABLE"))

    def test_unexpected_exception_becomes_internal_error(self):
        def boom(*a):
            raise RuntimeError("bug")
        self.wallet.get_balance = boom
        with self.assertLogs("payments", "ERROR"):
            p, _ = self.pay()
        self.assertEqual((p.status, p.failure_code), (S.FAILED, "INTERNAL_ERROR"))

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
        for kw in ({"amount": 0}, {"amount": -5}, {"currency": "DOGE"}, {"key": ""},
                   {"amount": 21_000_000 * 100_000_000 + 1}):
            with self.assertRaises(ValidationError):
                self.pay(**kw)

    def test_other_merchant_cannot_read_payment(self):
        p, _ = self.pay()
        other, _ = self.auth.register("XYZ", "bc1qother")
        with self.assertRaises(Exception) as ctx:
            self.svc.get_payment(other, p.id)
        self.assertEqual(ctx.exception.code, "PAYMENT_NOT_FOUND")

    def test_list_payments_newest_first_and_per_merchant(self):
        self.wallet.auto = 0
        a, _ = self.pay(key="idem-key-0001")
        b, _ = self.pay(key="idem-key-0002", amount=1_000)
        other, _ = self.auth.register("XYZ", "bc1qother")
        self.assertEqual([p.id for p in self.svc.list_payments(self.merchant)], [b.id, a.id])
        self.assertEqual(self.svc.list_payments(other), [])

    def test_listing_promotes_confirmed_payments(self):
        self.wallet.auto = 0
        p, _ = self.pay()
        self.wallet.mine(1)
        self.assertEqual(self.svc.list_payments(self.merchant)[0].status, S.COMPLETED)


class Customers(Base):
    def test_create_provisions_wallet(self):
        self.customers.create(self.merchant, "carol", "Carol", "carol@example.com")
        self.assertTrue(self.wallet.wallet_exists("carol"))
        self.assertEqual(self.wallet.get_balance("carol"), 0)

    def test_duplicate_id_refused_even_for_other_merchant(self):
        other, _ = self.auth.register("XYZ", "bc1qother")
        with self.assertRaises(CustomerAlreadyExists):
            self.customers.create(other, "alice", "Other Alice")

    def test_invalid_ids_refused(self):
        for bad in ("", "has space", "x" * 65, "semi;colon", "../etc"):
            with self.assertRaises(ValidationError):
                self.customers.create(self.merchant, bad, "Name")

    def test_list_only_own_customers(self):
        other, _ = self.auth.register("XYZ", "bc1qother")
        self.customers.create(other, "zed", "Zed")
        self.assertEqual([c.id for c in self.customers.list(self.merchant)], ["alice", "poor"])
        with self.assertRaises(CustomerNotFound):
            self.customers.get(other, "alice")


class Faucet(Base):
    def test_disabled_faucet_refuses(self):
        f = FaucetService(None, self.customers)
        self.assertFalse(f.enabled)
        with self.assertRaises(FeatureDisabled):
            f.fund(self.merchant, "alice", 1)
        with self.assertRaises(FeatureDisabled):
            f.mine(1)

    def test_fund_and_limits(self):
        f = FaucetService(self.wallet, self.customers)
        f.fund(self.merchant, "poor", 1_000)
        self.assertEqual(self.wallet.balances["poor"], 1_010)
        for amount in (0, -1, FaucetService.MIN_FUND - 1, FaucetService.MAX_FUND + 1):
            with self.assertRaises(ValidationError):
                f.fund(self.merchant, "poor", amount)
        other, _ = self.auth.register("XYZ", "bc1qother")
        with self.assertRaises(CustomerNotFound):
            f.fund(other, "poor", 1_000)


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

    def test_rejection_after_balance_confirmed_becomes_failed(self):
        p = Payment.new("m", PaymentRequest("c", 1, "BTC", "idem-key-0001"))
        p.transition(S.CUSTOMER_VERIFIED)
        p.transition(S.BALANCE_CONFIRMED)
        p.fail("INSUFFICIENT_FUNDS", "spent meanwhile", S.REJECTED)
        self.assertEqual(p.status, S.FAILED)


class Auth(Base):
    def test_valid_and_invalid_keys(self):
        self.assertEqual(self.auth.authenticate(self.key).id, self.merchant.id)
        for bad in (None, "", "wrong"):
            with self.assertRaises(AuthenticationError):
                self.auth.authenticate(bad)

    def test_payout_address_generated_when_missing(self):
        m, _ = self.auth.register("NoAddr")
        self.assertTrue(m.payout_address.startswith("mock-payout-"))

    def test_blank_name_refused(self):
        with self.assertRaises(ValidationError):
            self.auth.register("   ")


class WalletContract:
    """Run these against EVERY WalletGateway adapter (Liskov). Subclass and set self.wallet."""
    def test_lookup_balance_transfer(self):
        self.assertTrue(self.wallet.wallet_exists("alice"))
        self.assertFalse(self.wallet.wallet_exists("nobody"))
        before = self.wallet.get_balance("alice")
        tx = self.wallet.transfer("alice", "dest", 1_000)
        self.assertLess(self.wallet.get_balance("alice"), before)
        self.assertGreaterEqual(self.wallet.get_confirmations("alice", tx), 0)

    def test_create_wallet_is_idempotent(self):
        self.wallet.create_wallet("newbie")
        self.wallet.create_wallet("newbie")
        self.assertTrue(self.wallet.wallet_exists("newbie"))


class MockWalletContract(WalletContract, unittest.TestCase):
    def setUp(self):
        self.wallet = MockWallet({"alice": 50_000})


class BitcoinAmounts(unittest.TestCase):
    def test_amount_is_exact_string(self):
        from app.adapters.bitcoin_core_wallet import to_btc
        self.assertEqual(to_btc(1), "0.00000001")
        self.assertEqual(to_btc(30_000), "0.00030000")
        self.assertEqual(to_btc(2_100_000_000_000_000), "21000000.00000000")


if __name__ == "__main__":
    unittest.main()
