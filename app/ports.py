"""Ports: abstractions the core depends on (Dependency Inversion).
Wallet capabilities are split into small interfaces (Interface Segregation)."""
from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable

from app.domain.models import Merchant, Payment


class WalletLookup(Protocol):
    def wallet_exists(self, customer_id: str) -> bool: ...


class BalanceProvider(Protocol):
    def get_balance(self, customer_id: str) -> int: ...


class TransferExecutor(Protocol):
    def transfer(self, customer_id: str, to_address: str, amount: int) -> str:
        """Move funds out of the customer's wallet. Returns the transaction id."""
    def get_confirmations(self, customer_id: str, tx_id: str) -> int: ...


@runtime_checkable
class WalletGateway(WalletLookup, BalanceProvider, TransferExecutor, Protocol):
    """Full wallet contract. Every adapter (Bitcoin Core, mock, ...) implements it."""


class CustomerDataProvider(Protocol):
    def fetch(self, merchant: Merchant, customer_id: str) -> dict:
        """Ask the merchant service for customer data."""


class FeePolicy(Protocol):
    def estimate(self, amount: int) -> int: ...


class PaymentRepository(Protocol):
    def add(self, payment: Payment) -> None: ...
    def update(self, payment: Payment) -> None: ...
    def get(self, payment_id: str) -> Optional[Payment]: ...
    def get_by_idempotency(self, merchant_id: str, key: str) -> Optional[Payment]: ...


class MerchantRepository(Protocol):
    def add(self, merchant: Merchant) -> None: ...
    def get_by_key_hash(self, key_hash: str) -> Optional[Merchant]: ...
