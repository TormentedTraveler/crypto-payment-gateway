"""In-memory wallet. Used for unit tests and for demo mode (no blockchain needed)."""
from __future__ import annotations

import itertools
import threading
from typing import Dict

from app.domain.errors import InsufficientFunds, TransferFailed


class MockWallet:
    def __init__(self, balances: Dict[str, int] | None = None, fee: int = 0, auto_confirmations: int = 1):
        self.balances: Dict[str, int] = dict(balances or {})
        self.destinations: Dict[str, int] = {}
        self.fee, self.auto = fee, auto_confirmations
        self._conf: Dict[str, int] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def fund(self, customer_id: str, amount: int) -> None:
        self.balances[customer_id] = self.balances.get(customer_id, 0) + amount

    def wallet_exists(self, customer_id: str) -> bool:
        return customer_id in self.balances

    def get_balance(self, customer_id: str) -> int:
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

    def confirm(self, tx_id: str, n: int = 1) -> None:  # test helper: "mine a block"
        self._conf[tx_id] = self._conf.get(tx_id, 0) + n
