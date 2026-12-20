"""Ports: abstractions the core depends on (Dependency Inversion).
Wallet capabilities are split into small interfaces (Interface Segregation)."""
from __future__ import annotations

from typing import List, Optional, Protocol, runtime_checkable

from app.domain.models import Customer, Merchant, Payment


class WalletLookup(Protocol):
    def wallet_exists(self, customer_id: str) -> bool: ...


class BalanceProvider(Protocol):
    def get_balance(self, customer_id: str) -> int: ...


class TransferExecutor(Protocol):
    def transfer(self, customer_id: str, to_address: str, amount: int) -> str:
        """Move funds out of the customer's wallet. Returns the transaction id."""
    def get_confirmations(self, customer_id: str, tx_id: str) -> int: ...


class WalletProvisioner(Protocol):
    def create_wallet(self, customer_id: str) -> None:
        """Create the customer's wallet. Idempotent: an existing wallet is kept."""
    def new_payout_address(self, merchant_id: str) -> str:
        """A fresh receive address held by the gateway, for a merchant that gave none."""


class Faucet(Protocol):
    """Test networks only (regtest / mock): create coins and confirm transactions."""
    def fund(self, customer_id: str, amount: int) -> str: ...
    def mine(self, blocks: int = 1) -> int: ...


@runtime_checkable
class WalletGateway(WalletLookup, BalanceProvider, TransferExecutor, WalletProvisioner, Protocol):
    """Full wallet contract. Every adapter (Bitcoin Core, mock, ...) implements it."""


class FeePolicy(Protocol):
    def estimate(self, amount: int) -> int: ...


class PaymentRepository(Protocol):
    def add(self, payment: Payment) -> None: ...
    def update(self, payment: Payment) -> None: ...
    def get(self, payment_id: str) -> Optional[Payment]: ...
    def get_by_idempotency(self, merchant_id: str, key: str) -> Optional[Payment]: ...
    def list_by_merchant(self, merchant_id: str, limit: int = 50) -> List[Payment]: ...


class MerchantRepository(Protocol):
    def add(self, merchant: Merchant) -> None: ...
    def get_by_key_hash(self, key_hash: str) -> Optional[Merchant]: ...


class CustomerRepository(Protocol):
    def add(self, customer: Customer) -> None: ...
    def get(self, customer_id: str) -> Optional[Customer]: ...
    def update(self, customer: Customer) -> None: ...
    def list_by_merchant(self, merchant_id: str) -> List[Customer]: ...
    def list_all(self) -> List[Customer]: ...
