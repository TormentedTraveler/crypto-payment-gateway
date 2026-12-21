"""Merchant dashboard accounts: email + password, server-side sessions, API key rotation.

API keys stay the credential for server-to-server calls; people use email + password.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from app.domain.errors import (AuthenticationError, DuplicateEmail, EmailTaken, FeatureDisabled,
                               InvalidCredentials, TooManyAttempts, ValidationError)
from app.domain.models import Merchant, Session
from app.ports import MerchantRepository, SessionRepository
from app.services.components import MerchantAuthenticator, hash_key

EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
SESSION_TTL = 7 * 24 * 3600


def normalize_email(email: str) -> str:
    return email.strip().lower()


class PasswordHasher:
    """scrypt (memory-hard, standard library). Stored as scrypt$n$r$p$salt$hash."""

    def __init__(self, n: int = 2 ** 14, r: int = 8, p: int = 1):
        self.n, self.r, self.p = n, r, p

    def hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(password.encode(), salt=salt, n=self.n, r=self.r, p=self.p, dklen=32)
        b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
        return f"scrypt${self.n}${self.r}${self.p}${b64(salt)}${b64(digest)}"

    @staticmethod
    def verify(password: str, stored: str) -> bool:
        try:
            algo, n, r, p, salt, digest = stored.split("$")
            if algo != "scrypt":
                return False
            expected = base64.b64decode(digest)
            got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt),
                                 n=int(n), r=int(r), p=int(p), dklen=len(expected))
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(got, expected)


class LoginThrottle:
    """Locks an email for `lock_seconds` after `max_failures` wrong passwords in that window.
    In-process, like the payment lock; a reverse proxy should also rate-limit."""

    def __init__(self, max_failures: int = 5, lock_seconds: int = 300,
                 clock: Callable[[], float] = time.monotonic):
        self.max, self.window, self.clock = max_failures, lock_seconds, clock
        self._failures: Dict[str, List[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str) -> List[float]:
        now = self.clock()
        fresh = [t for t in self._failures.get(key, []) if now - t < self.window]
        self._failures[key] = fresh
        return fresh

    def check(self, key: str) -> None:
        with self._lock:
            if len(self._recent(key)) >= self.max:
                raise TooManyAttempts("Too many failed sign-in attempts. Try again in a few minutes.")

    def failed(self, key: str) -> None:
        with self._lock:
            self._recent(key).append(self.clock())

    def succeeded(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


class AccountService:
    def __init__(self, merchants: MerchantRepository, sessions: SessionRepository,
                 registrar: MerchantAuthenticator, hasher: PasswordHasher | None = None,
                 throttle: LoginThrottle | None = None, allow_signup: bool = True,
                 clock: Callable[[], float] = time.time):
        self._merchants, self._sessions, self._registrar = merchants, sessions, registrar
        self._hasher = hasher or PasswordHasher()
        self._throttle = throttle or LoginThrottle()
        self.allow_signup = allow_signup
        self._clock = clock
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(16))

    # ------------------------------------------------------------ accounts
    @staticmethod
    def validate(email: str, password: str) -> str:
        email = normalize_email(email)
        if not EMAIL.match(email) or len(email) > 254:
            raise ValidationError("Enter a valid email address")
        if not 8 <= len(password) <= 128:
            raise ValidationError("Password must be 8-128 characters")
        return email

    def create_account(self, name: str, email: str, password: str,
                       payout_address: str = "") -> Tuple[Merchant, str]:
        """Used by public sign-up and by the admin endpoint. Returns (merchant, api_key)."""
        email = self.validate(email, password)
        if self._merchants.get_by_email(email):
            raise EmailTaken("An account with this email already exists")
        try:
            return self._registrar.register(name, payout_address, email=email,
                                            password_hash=self._hasher.hash(password))
        except DuplicateEmail:  # concurrent sign-up with the same email
            raise EmailTaken("An account with this email already exists")

    def signup(self, name: str, email: str, password: str) -> Tuple[Merchant, str]:
        if not self.allow_signup:
            raise FeatureDisabled("Sign-up is disabled on this gateway")
        merchant, _ = self.create_account(name, email, password)
        return merchant, self._new_session(merchant)

    def login(self, email: str, password: str) -> Tuple[Merchant, str]:
        email = normalize_email(email)
        self._throttle.check(email)
        m = self._merchants.get_by_email(email)
        # always run scrypt, so response time does not reveal whether the email exists
        ok = self._hasher.verify(password, m.password_hash if m and m.password_hash else self._dummy_hash)
        if not (m and m.password_hash and ok and m.active):
            self._throttle.failed(email)
            raise InvalidCredentials("Incorrect email or password")
        self._throttle.succeeded(email)
        return m, self._new_session(m)

    def rotate_api_key(self, merchant: Merchant) -> str:
        api_key = secrets.token_urlsafe(32)
        merchant.api_key_hash = hash_key(api_key)
        self._merchants.update(merchant)
        return api_key  # the old key stops working immediately

    # ------------------------------------------------------------ sessions
    def _new_session(self, merchant: Merchant) -> str:
        now = int(self._clock())
        self._sessions.delete_expired(now)
        token = secrets.token_urlsafe(32)
        self._sessions.add(Session(hash_key(token), merchant.id, now + SESSION_TTL))
        return token  # goes into an HttpOnly cookie; only its hash is stored

    def merchant_for_session(self, token: Optional[str]) -> Merchant:
        s = self._sessions.get(hash_key(token)) if token else None
        if not s or s.expires_at <= int(self._clock()):
            raise AuthenticationError("Your session has expired. Please sign in again.")
        m = self._merchants.get(s.merchant_id)
        if not m or not m.active:
            raise AuthenticationError("Account is blocked")
        return m

    def logout(self, token: Optional[str]) -> None:
        if token:
            self._sessions.delete(hash_key(token))
