"""Small single-purpose collaborators used by PaymentService (Single Responsibility)."""
from __future__ import annotations

import hashlib
import secrets
import threading
import uuid
from typing import Dict, Tuple

from app.domain.errors import (AuthenticationError, CustomerInactive, InsufficientFunds,
                               InvalidCustomerData, WalletNotFound)
from app.domain.models import Merchant, Payment
from app.ports import BalanceProvider, FeePolicy, MerchantRepository, WalletLookup


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


class FixedFeePolicy:
    """Strategy: a flat fee reserve. Swap for a dynamic estimator without touching the service."""
    def __init__(self, fee: int):
        self.fee = fee

    def estimate(self, amount: int) -> int:
        return self.fee


class MerchantAuthenticator:
    def __init__(self, merchants: MerchantRepository):
        self._merchants = merchants

    def authenticate(self, api_key: str | None) -> Merchant:
        if not api_key:
            raise AuthenticationError("Missing X-API-Key")
        m = self._merchants.get_by_key_hash(hash_key(api_key))
        if not m or not m.active:
            raise AuthenticationError("Invalid or blocked API key")
        return m

    def register(self, name: str, callback_url: str, payout_address: str) -> Tuple[Merchant, str]:
        api_key = secrets.token_urlsafe(32)
        m = Merchant(id=str(uuid.uuid4()), name=name, api_key_hash=hash_key(api_key),
                     callback_url=callback_url.rstrip("/"), payout_address=payout_address)
        self._merchants.add(m)
        return m, api_key  # plain key is shown once, only the hash is stored


class CustomerVerifier:
    def __init__(self, wallets: WalletLookup):
        self._wallets = wallets

    def verify_wallet(self, customer_id: str) -> None:
        if not self._wallets.wallet_exists(customer_id):
            raise WalletNotFound(f"No wallet for customer '{customer_id}'")

    @staticmethod
    def validate_data(data: dict, customer_id: str) -> None:
        if not isinstance(data, dict) or str(data.get("customer_id")) != customer_id:
            raise InvalidCustomerData("Merchant returned data for a different or unknown customer")
        if data.get("active") is False:
            raise CustomerInactive("Customer is not active")


class BalanceChecker:
    def __init__(self, balances: BalanceProvider, fees: FeePolicy):
        self._balances, self._fees = balances, fees

    def ensure_sufficient(self, customer_id: str, amount: int) -> int:
        balance = self._balances.get_balance(customer_id)  # the second, separate wallet request
        needed = amount + self._fees.estimate(amount)
        if balance < needed:
            raise InsufficientFunds(f"Balance {balance} is below required {needed}")
        return balance


class ReceiptGenerator:
    def build(self, p: Payment) -> dict:
        return {"payment_id": p.id, "merchant_id": p.merchant_id, "customer_id": p.customer_id,
                "amount": p.amount, "currency": p.currency, "description": p.description,
                "tx_id": p.tx_id, "status": p.status.value, "issued_at": p.updated_at}

    def build_error(self, p: Payment) -> dict:
        return {"payment_id": p.id, "status": p.status.value,
                "error": {"code": p.failure_code, "message": p.failure_message}}


class KeyedLocks:
    """One lock per customer wallet: stops two concurrent payments spending the same funds.
    (Single-process. For several instances use a DB/Redis lock - see README.)"""
    def __init__(self):
        self._guard = threading.Lock()
        self._locks: Dict[str, threading.Lock] = {}

    def lock(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())
