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


def to_btc(sats: int) -> str:
    """Exact 8-decimal string. Bitcoin Core accepts amounts as strings, so no float rounding."""
    return f"{Decimal(sats) / SATS:.8f}"


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class BitcoinCoreWallet:
    PAYOUT_WALLET = "payouts"   # holds addresses generated for merchants that gave none

    def __init__(self, url: str, user: str, password: str,
                 wallet_prefix: str = "customer_", timeout: float = 30.0):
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

    def _is_available(self, name: str) -> bool:
        """True if the wallet is loaded (loads it from disk when needed)."""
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

    def _ensure(self, name: str) -> None:
        if self._is_available(name):
            return
        try:
            self._rpc("createwallet", [name])
        except RpcError as e:
            if e.code not in (-4, -35):  # created concurrently / already loaded
                raise WalletUnavailable(e.message)

    # ------------------------------------------------------ WalletProvisioner
    def create_wallet(self, customer_id: str) -> None:
        if not _ID.match(customer_id):
            raise WalletUnavailable("invalid customer id for a wallet name")
        self._ensure(self._name(customer_id))

    def new_payout_address(self, merchant_id: str) -> str:
        self._ensure(self.PAYOUT_WALLET)
        try:
            return self._rpc("getnewaddress", [f"merchant:{merchant_id}"], wallet=self.PAYOUT_WALLET)
        except RpcError as e:
            raise WalletUnavailable(e.message)

    # --------------------------------------------------------- WalletGateway
    def wallet_exists(self, customer_id: str) -> bool:
        return bool(_ID.match(customer_id)) and self._is_available(self._name(customer_id))

    def get_balance(self, customer_id: str) -> int:
        """Spendable funds: confirmed + our own unconfirmed change ("trusted").
        `getbalance minconf=1` would hide change from a previous payment and wrongly refuse
        a second payment until the next block, although the node can spend that change."""
        try:
            b = self._rpc("getbalances", wallet=self._name(customer_id))
        except RpcError as e:
            raise WalletUnavailable(e.message)
        return int(Decimal(b["mine"]["trusted"]) * SATS)

    def transfer(self, customer_id: str, to_address: str, amount: int) -> str:
        try:
            return self._rpc("sendtoaddress", [to_address, to_btc(amount)],
                             wallet=self._name(customer_id))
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


class RegtestFaucet:
    """Faucet for regtest only: a 'miner' wallet mines coins and hands them out."""
    MINER = "miner"

    def __init__(self, wallet: BitcoinCoreWallet):
        self._w = wallet

    def _miner_address(self) -> str:
        self._w._ensure(self.MINER)
        return self._w._rpc("getnewaddress", wallet=self.MINER)

    def mine(self, blocks: int = 1) -> int:
        try:
            self._w._rpc("generatetoaddress", [blocks, self._miner_address()])
        except RpcError as e:
            raise WalletUnavailable(e.message)
        return blocks

    def fund(self, customer_id: str, amount: int) -> str:
        try:
            miner = self._miner_address()
            spendable = Decimal(self._w._rpc("getbalances", wallet=self.MINER)["mine"]["trusted"])
            if spendable * SATS < amount + 1_000_000:
                self._w._rpc("generatetoaddress", [101, miner])  # coinbase needs 100 blocks to mature
            to = self._w._rpc("getnewaddress", wallet=self._w._name(customer_id))
            tx = self._w._rpc("sendtoaddress", [to, to_btc(amount)], wallet=self.MINER)
            self._w._rpc("generatetoaddress", [1, miner])         # confirm the funding
            return tx
        except RpcError as e:
            raise WalletUnavailable(e.message)
