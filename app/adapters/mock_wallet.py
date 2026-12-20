"""In-memory wallet. Used for unit tests, CI/Selenium and demo mode (no blockchain needed).
Behaves like a regtest node: transfers wait for a "block" unless auto_confirmations > 0."""
from __future__ import annotations

import itertools
import threading
from typing import Dict

from app.domain.errors import InsufficientFunds, TransferFailed, WalletNotFound


class MockWallet:
    def __init__(self, balances: Dict[str, int] | None = None, fee: int = 0, auto_confirmations: int = 1):
        self.balances: Dict[str, int] = dict(balances or {})
        self.destinations: Dict[str, int] = {}
        self.fee, self.auto = fee, auto_confirmations
        self._conf: Dict[str, int] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    # ---------------------------------------------------------- provisioning
    def create_wallet(self, customer_id: str) -> None:
        with self._lock:
            self.balances.setdefault(customer_id, 0)

    def new_payout_address(self, merchant_id: str) -> str:
        return f"mock-payout-{merchant_id[:8]}"

    # --------------------------------------------------------- WalletGateway
    def wallet_exists(self, customer_id: str) -> bool:
        return customer_id in self.balances

    def get_balance(self, customer_id: str) -> int:
        if customer_id not in self.balances:
            raise WalletNotFound(f"No wallet for customer '{customer_id}'")
        return self.balances[customer_id]

    def transfer(self, customer_id: str, to_address: str, amount: int) -> str:
        with self._lock:
            if customer_id not in self.balances:
                raise TransferFailed("wallet not found")
            if self.balances[customer_id] < amount + self.fee:
                raise InsufficientFunds("wallet balance too low")
            self.balances[customer_id] -= amount + self.fee
            self.destinations[to_address] = self.destinations.get(to_address, 0) + amount
            tx = f"mocktx{next(self._ids):08d}"
            self._conf[tx] = self.auto
            return tx

    def get_confirmations(self, customer_id: str, tx_id: str) -> int:
        return self._conf.get(tx_id, 0)

    # ---------------------------------------------------------------- Faucet
    def fund(self, customer_id: str, amount: int) -> str:
        with self._lock:
            if customer_id not in self.balances:
                raise WalletNotFound(f"No wallet for customer '{customer_id}'")
            self.balances[customer_id] += amount
            return f"mockfund{next(self._ids):08d}"

    def mine(self, blocks: int = 1) -> int:
        """'Mine' blocks: every known transaction gains confirmations."""
        with self._lock:
            for tx in self._conf:
                self._conf[tx] += blocks
        return blocks

    def confirm(self, tx_id: str, n: int = 1) -> None:  # test helper: confirm one tx
        self._conf[tx_id] = self._conf.get(tx_id, 0) + n
