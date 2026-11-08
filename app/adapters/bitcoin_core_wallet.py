"""Adapter for Bitcoin Core (open source) over JSON-RPC. Implements WalletGateway.

Custodial model: every customer has a wallet inside the node, named '<prefix><customer_id>'.
Use regtest/testnet. Uses only the standard library.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from decimal import Decimal
from urllib.parse import quote

from app.domain.errors import InsufficientFunds, TransferFailed, WalletUnavailable

SATS = Decimal(100_000_000)
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class BitcoinCoreWallet:
    def __init__(self, url: str, user: str, password: str,
                 wallet_prefix: str = "customer_", timeout: float = 10.0):
        self.url = url.rstrip("/")
        self.prefix, self.timeout = wallet_prefix, timeout
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self._headers = {"Content-Type": "application/json", "Authorization": f"Basic {token}"}

    # ---------------------------------------------------------------- RPC core
    def _rpc(self, method: str, params: list | None = None, wallet: str | None = None):
        url = self.url + (f"/wallet/{quote(wallet)}" if wallet is not None else "")
        body = json.dumps({"jsonrpc": "1.0", "id": "pgs", "method": method,
                           "params": params or []}).encode()
        req = urllib.request.Request(url, body, self._headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read(), parse_float=Decimal)
        except urllib.error.HTTPError as e:  # Bitcoin Core returns RPC errors with HTTP 4xx/5xx
            try:
                data = json.loads(e.read(), parse_float=Decimal)
            except Exception:
                raise WalletUnavailable(f"wallet node HTTP {e.code}")
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise WalletUnavailable(f"wallet node unreachable: {e}")
        if data.get("error"):
            raise RpcError(data["error"]["code"], data["error"]["message"])
        return data["result"]

    def _name(self, customer_id: str) -> str:
        return f"{self.prefix}{customer_id}"

    # --------------------------------------------------------- WalletGateway
    def wallet_exists(self, customer_id: str) -> bool:
        if not _ID.match(customer_id):
            return False
        name = self._name(customer_id)
        try:
            if name in self._rpc("listwallets"):
                return True
            on_disk = {w["name"] for w in self._rpc("listwalletdir")["wallets"]}
            if name not in on_disk:
                return False
            self._rpc("loadwallet", [name])
            return True
        except RpcError as e:
            if e.code == -35:  # already loaded
                return True
            raise WalletUnavailable(e.message)

    def get_balance(self, customer_id: str) -> int:
        try:
            btc = self._rpc("getbalance", ["*", 1], wallet=self._name(customer_id))  # confirmed funds only
        except RpcError as e:
            raise WalletUnavailable(e.message)
        return int(Decimal(btc) * SATS)

    def transfer(self, customer_id: str, to_address: str, amount: int) -> str:
        btc = float(Decimal(amount) / SATS)  # <= 8 decimals
        try:
            return self._rpc("sendtoaddress", [to_address, btc], wallet=self._name(customer_id))
        except RpcError as e:
            if e.code == -6:
                raise InsufficientFunds(e.message)
            raise TransferFailed(e.message)

    def get_confirmations(self, customer_id: str, tx_id: str) -> int:
        try:
            tx = self._rpc("gettransaction", [tx_id], wallet=self._name(customer_id))
        except RpcError as e:
            raise TransferFailed(e.message)
        return max(int(tx.get("confirmations", 0)), 0)
