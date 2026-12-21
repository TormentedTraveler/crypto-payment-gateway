from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    database_url: str = ""                    # set => PostgreSQL, empty => SQLite file
    database_path: str = "payments.db"
    wallet_backend: str = "mock"              # "mock" | "bitcoin"
    bitcoin_rpc_url: str = "http://bitcoind:18443"
    bitcoin_rpc_user: str = "pgs"
    bitcoin_rpc_password: str = ""
    required_confirmations: int = 1
    fee_reserve_sats: int = 10_000
    admin_token: str = ""
    enable_faucet: bool = False               # regtest/mock only: fund wallets + mine blocks from the UI
    mock_auto_confirmations: int = 0          # mock: 0 = wait for "mine block", like regtest
    allow_signup: bool = True                 # public "Create account" page
    cookie_secure: bool = False               # set true once the site is served over HTTPS

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        return cls(
            database_url=e("DATABASE_URL", ""),
            database_path=e("DATABASE_PATH", "payments.db"),
            wallet_backend=e("WALLET_BACKEND", "mock"),
            bitcoin_rpc_url=e("BITCOIN_RPC_URL", "http://bitcoind:18443"),
            bitcoin_rpc_user=e("BITCOIN_RPC_USER", "pgs"),
            bitcoin_rpc_password=e("BITCOIN_RPC_PASSWORD", ""),
            required_confirmations=int(e("REQUIRED_CONFIRMATIONS", "1")),
            fee_reserve_sats=int(e("FEE_RESERVE_SATS", "10000")),
            admin_token=e("ADMIN_TOKEN", ""),
            enable_faucet=_bool(e("ENABLE_FAUCET", "false")),
            mock_auto_confirmations=int(e("MOCK_AUTO_CONFIRMATIONS", "0")),
            allow_signup=_bool(e("ALLOW_SIGNUP", "true")),
            cookie_secure=_bool(e("COOKIE_SECURE", "false")),
        )
