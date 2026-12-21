"""Dashboard accounts: password hashing, sign-up, login, throttle, sessions, key rotation."""
import os
import tempfile
import unittest

from app.adapters.mock_wallet import MockWallet
from app.adapters.sqlite_repositories import SqliteMerchantRepository, SqliteSessionRepository
from app.domain.errors import (AuthenticationError, EmailTaken, FeatureDisabled, InvalidCredentials,
                               TooManyAttempts, ValidationError)
from app.services.accounts import SESSION_TTL, AccountService, LoginThrottle, PasswordHasher
from app.services.components import MerchantAuthenticator

FAST = PasswordHasher(n=2 ** 4)  # cheap parameters: the tests check logic, not hardness


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class PasswordHasherTest(unittest.TestCase):
    def test_hash_and_verify(self):
        stored = FAST.hash("correct horse")
        self.assertTrue(stored.startswith("scrypt$"))
        self.assertTrue(FAST.verify("correct horse", stored))
        self.assertFalse(FAST.verify("wrong horse", stored))

    def test_same_password_gets_different_salt(self):
        self.assertNotEqual(FAST.hash("same-password"), FAST.hash("same-password"))

    def test_garbage_stored_value_never_verifies(self):
        for bad in ("", "plain", "md5$x$y$z$a$b", "scrypt$1$2$3$!!$??"):
            self.assertFalse(PasswordHasher.verify("x", bad))

    def test_default_parameters_are_strong(self):
        self.assertIn("scrypt$16384$8$1$", PasswordHasher().hash("x"))


class LoginThrottleTest(unittest.TestCase):
    def test_locks_after_max_failures_and_unlocks_later(self):
        clock = Clock()
        t = LoginThrottle(max_failures=3, lock_seconds=60, clock=clock)
        for _ in range(3):
            t.check("a@x.io")
            t.failed("a@x.io")
        with self.assertRaises(TooManyAttempts):
            t.check("a@x.io")
        t.check("b@x.io")  # other accounts unaffected
        clock.t += 61
        t.check("a@x.io")

    def test_success_resets(self):
        t = LoginThrottle(max_failures=2)
        t.failed("a@x.io")
        t.succeeded("a@x.io")
        t.failed("a@x.io")
        t.check("a@x.io")


class AccountServiceTest(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.addCleanup(os.unlink, self.db)
        self.clock = Clock()
        self.merchants = SqliteMerchantRepository(self.db)
        self.auth = MerchantAuthenticator(self.merchants, MockWallet())
        self.svc = AccountService(self.merchants, SqliteSessionRepository(self.db), self.auth,
                                  hasher=FAST, throttle=LoginThrottle(max_failures=3, clock=self.clock),
                                  clock=self.clock)

    def test_signup_creates_merchant_and_session(self):
        m, token = self.svc.signup("Coffee Co", "  Owner@Example.COM ", "s3cret-pass")
        self.assertEqual(m.email, "owner@example.com")          # normalised
        self.assertNotIn("s3cret-pass", m.password_hash)
        self.assertEqual(self.svc.merchant_for_session(token).id, m.id)
        self.assertTrue(m.payout_address)                       # generated

    def test_signup_validation(self):
        for email, pw in (("not-an-email", "longenough"), ("a@b.c", "longenough"),
                          ("ok@example.com", "short"), ("ok@example.com", "x" * 129)):
            with self.assertRaises(ValidationError):
                self.svc.signup("Shop", email, pw)
        with self.assertRaises(ValidationError):
            self.svc.signup("   ", "ok@example.com", "longenough")

    def test_duplicate_email_case_insensitive(self):
        self.svc.signup("A", "dup@example.com", "longenough")
        with self.assertRaises(EmailTaken):
            self.svc.signup("B", "DUP@example.com", "longenough")

    def test_signup_can_be_disabled(self):
        self.svc.allow_signup = False
        with self.assertRaises(FeatureDisabled):
            self.svc.signup("A", "a@example.com", "longenough")
        m, _ = self.svc.create_account("A", "a@example.com", "longenough")  # admin path still works
        self.assertEqual(m.email, "a@example.com")

    def test_login(self):
        m, _ = self.svc.signup("A", "a@example.com", "longenough")
        got, token = self.svc.login("A@example.com", "longenough")
        self.assertEqual(got.id, m.id)
        self.assertEqual(self.svc.merchant_for_session(token).id, m.id)

    def test_wrong_password_and_unknown_email_look_the_same(self):
        self.svc.signup("A", "a@example.com", "longenough")
        for email, pw in (("a@example.com", "wrong-pass"), ("nobody@example.com", "longenough")):
            with self.assertRaises(InvalidCredentials) as ctx:
                self.svc.login(email, pw)
            self.assertEqual(ctx.exception.message, "Incorrect email or password")

    def test_api_key_only_merchant_cannot_log_in(self):
        self.auth.register("Legacy")
        with self.assertRaises(InvalidCredentials):
            self.svc.login("", "anything-at-all")

    def test_blocked_merchant_cannot_log_in_or_use_session(self):
        m, token = self.svc.signup("A", "a@example.com", "longenough")
        m.active = False
        self.merchants.update(m)
        with self.assertRaises(InvalidCredentials):
            self.svc.login("a@example.com", "longenough")
        with self.assertRaises(AuthenticationError):
            self.svc.merchant_for_session(token)

    def test_brute_force_is_throttled(self):
        self.svc.signup("A", "a@example.com", "longenough")
        for _ in range(3):
            with self.assertRaises(InvalidCredentials):
                self.svc.login("a@example.com", "guess-guess")
        with self.assertRaises(TooManyAttempts):
            self.svc.login("a@example.com", "longenough")   # even the right password, while locked

    def test_session_expiry_and_logout(self):
        _, token = self.svc.signup("A", "a@example.com", "longenough")
        self.svc.logout(token)
        with self.assertRaises(AuthenticationError):
            self.svc.merchant_for_session(token)
        _, token = self.svc.login("a@example.com", "longenough")
        self.clock.t += SESSION_TTL + 1
        with self.assertRaises(AuthenticationError):
            self.svc.merchant_for_session(token)
        for bad in (None, "", "forged-token"):
            with self.assertRaises(AuthenticationError):
                self.svc.merchant_for_session(bad)

    def test_rotate_api_key_invalidates_old_key(self):
        m, old_key = self.svc.create_account("A", "a@example.com", "longenough")
        self.assertEqual(self.auth.authenticate(old_key).id, m.id)
        new_key = self.svc.rotate_api_key(m)
        self.assertEqual(self.auth.authenticate(new_key).id, m.id)
        with self.assertRaises(AuthenticationError):
            self.auth.authenticate(old_key)


if __name__ == "__main__":
    unittest.main()
