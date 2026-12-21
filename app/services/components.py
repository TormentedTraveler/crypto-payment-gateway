"""Small single-purpose collaborators used by PaymentService (Single Responsibility)."""
from __future__ import annotations

import hashlib
import secrets
import threading
import uuid
from typing import Dict, List, Optional, Tuple

from app.domain.errors import (AuthenticationError, CustomerAlreadyExists, CustomerInactive,
                               CustomerNotFound, DuplicateCustomer, FeatureDisabled,
                               InsufficientFunds, ValidationError, WalletNotFound)
from app.domain.models import IDENTIFIER, Customer, Merchant, Payment
from app.ports import (BalanceProvider, CustomerRepository, Faucet, FeePolicy, MerchantRepository,
                       WalletLookup, WalletProvisioner)


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


class FixedFeePolicy:
    """Strategy: a flat fee reserve. Swap for a dynamic estimator without touching the service."""
    def __init__(self, fee: int):
        self.fee = fee

    def estimate(self, amount: int) -> int:
        return self.fee


class MerchantAuthenticator:
    def __init__(self, merchants: MerchantRepository, wallets: WalletProvisioner):
        self._merchants, self._wallets = merchants, wallets

    def authenticate(self, api_key: str | None) -> Merchant:
        if not api_key:
            raise AuthenticationError("Missing X-API-Key")
        m = self._merchants.get_by_key_hash(hash_key(api_key))
        if not m or not m.active:
            raise AuthenticationError("Invalid or blocked API key")
        return m

    def register(self, name: str, payout_address: str = "", email: Optional[str] = None,
                 password_hash: str = "") -> Tuple[Merchant, str]:
        name, payout_address = name.strip(), payout_address.strip()
        if not name:
            raise ValidationError("business name is required")
        merchant_id = str(uuid.uuid4())
        api_key = secrets.token_urlsafe(32)
        payout = payout_address or self._wallets.new_payout_address(merchant_id)
        m = Merchant(id=merchant_id, name=name, api_key_hash=hash_key(api_key), payout_address=payout,
                     email=email, password_hash=password_hash)
        self._merchants.add(m)
        return m, api_key  # plain key is shown once, only the hash is stored


class CustomerRegistry:
    """The gateway's own customer records. Replaces the old HTTP callback to the merchant."""
    def __init__(self, customers: CustomerRepository, wallets: WalletProvisioner):
        self._customers, self._wallets = customers, wallets

    def create(self, merchant: Merchant, customer_id: str, name: str, email: str = "") -> Customer:
        customer_id, name = customer_id.strip(), name.strip()
        if not IDENTIFIER.match(customer_id):
            raise ValidationError("customer_id: 1-64 characters, letters, digits, '-' or '_'")
        if not name:
            raise ValidationError("customer name is required")
        if self._customers.get(customer_id):
            raise CustomerAlreadyExists(f"customer '{customer_id}' already exists")
        # wallet first (idempotent): if the node is down no record is left without a wallet
        self._wallets.create_wallet(customer_id)
        c = Customer(id=customer_id, merchant_id=merchant.id, name=name, email=email.strip())
        try:
            self._customers.add(c)
        except DuplicateCustomer:  # lost a race with a concurrent identical request
            raise CustomerAlreadyExists(f"customer '{customer_id}' already exists")
        return c

    def get(self, merchant: Merchant, customer_id: str) -> Customer:
        c = self._customers.get(customer_id)
        if not c or c.merchant_id != merchant.id:  # another merchant's customer looks the same as none
            raise CustomerNotFound(f"Unknown customer '{customer_id}'")
        return c

    def list(self, merchant: Merchant) -> List[Customer]:
        return self._customers.list_by_merchant(merchant.id)

    def set_active(self, merchant: Merchant, customer_id: str, active: bool) -> Customer:
        c = self.get(merchant, customer_id)
        c.active = active
        self._customers.update(c)
        return c


class CustomerVerifier:
    def __init__(self, customers: CustomerRegistry, wallets: WalletLookup):
        self._customers, self._wallets = customers, wallets

    def verify(self, merchant: Merchant, customer_id: str) -> Customer:
        c = self._customers.get(merchant, customer_id)          # raises CustomerNotFound
        if not c.active:
            raise CustomerInactive("Customer is not active")
        if not self._wallets.wallet_exists(customer_id):
            raise WalletNotFound(f"No wallet for customer '{customer_id}'")
        return c


class BalanceChecker:
    def __init__(self, balances: BalanceProvider, fees: FeePolicy):
        self._balances, self._fees = balances, fees

    def ensure_sufficient(self, customer_id: str, amount: int) -> int:
        balance = self._balances.get_balance(customer_id)
        needed = amount + self._fees.estimate(amount)
        if balance < needed:
            raise InsufficientFunds(f"Balance {balance} is below required {needed}")
        return balance


class FaucetService:
    """Wraps a Faucet so the API can say 'disabled' on real networks."""
    MIN_FUND = 1_000        # Bitcoin Core refuses outputs below the dust limit (~546 sat)
    MAX_FUND = 100_000_000  # 1 BTC per call

    def __init__(self, faucet: Optional[Faucet], customers: CustomerRegistry):
        self._faucet, self._customers = faucet, customers

    @property
    def enabled(self) -> bool:
        return self._faucet is not None

    def _require(self) -> Faucet:
        if self._faucet is None:
            raise FeatureDisabled("Faucet is only available on test networks")
        return self._faucet

    def fund(self, merchant: Merchant, customer_id: str, amount: int) -> str:
        faucet = self._require()
        if not self.MIN_FUND <= amount <= self.MAX_FUND:
            raise ValidationError(f"amount must be between {self.MIN_FUND} and {self.MAX_FUND} satoshi")
        self._customers.get(merchant, customer_id)
        return faucet.fund(customer_id, amount)

    def mine(self, blocks: int) -> int:
        faucet = self._require()
        if not 1 <= blocks <= 10:
            raise ValidationError("blocks must be between 1 and 10")
        return faucet.mine(blocks)


class ReceiptGenerator:
    def build(self, p: Payment) -> dict:
        return {"payment_id": p.id, "merchant_id": p.merchant_id, "customer_id": p.customer_id,
                "amount": p.amount, "currency": p.currency, "description": p.description,
                "tx_id": p.tx_id, "status": p.status.value, "created_at": p.created_at,
                "issued_at": p.updated_at}

    def build_error(self, p: Payment) -> dict:
        return {"payment_id": p.id, "merchant_id": p.merchant_id, "customer_id": p.customer_id,
                "amount": p.amount, "currency": p.currency, "description": p.description,
                "tx_id": p.tx_id, "status": p.status.value, "created_at": p.created_at,
                "issued_at": p.updated_at,
                "error": {"code": p.failure_code, "message": p.failure_message}}

    def summary(self, p: Payment) -> dict:
        return self.build(p) | {"failure_code": p.failure_code}


class KeyedLocks:
    """One lock per customer wallet: stops two concurrent payments spending the same funds.
    (Single-process. For several instances use a DB/Redis lock - see README.)"""
    def __init__(self):
        self._guard = threading.Lock()
        self._locks: Dict[str, threading.Lock] = {}

    def lock(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())
