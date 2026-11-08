"""Composition root: the ONLY place where concrete classes are chosen and injected."""
from __future__ import annotations

from dataclasses import dataclass

from app.adapters.bitcoin_core_wallet import BitcoinCoreWallet
from app.adapters.http_customer_data import HttpCustomerDataClient
from app.adapters.mock_wallet import MockWallet
from app.adapters.sqlite_repositories import SqliteMerchantRepository, SqlitePaymentRepository
from app.config import Settings
from app.services.components import (BalanceChecker, CustomerVerifier, FixedFeePolicy,
                                     MerchantAuthenticator, ReceiptGenerator)
from app.services.payment_service import PaymentService


@dataclass
class Container:
    settings: Settings
    auth: MerchantAuthenticator
    payments: PaymentService
    receipts: ReceiptGenerator


def build_wallet(s: Settings):
    if s.wallet_backend == "bitcoin":
        return BitcoinCoreWallet(s.bitcoin_rpc_url, s.bitcoin_rpc_user, s.bitcoin_rpc_password)
    seed = {k: int(v) for k, v in (p.split("=") for p in s.demo_seed.split(",") if p)}
    return MockWallet(seed, fee=0)


def build_repositories(s: Settings):
    """Choose the storage adapter. Nothing else in the app knows which database is used."""
    if s.database_url:
        from app.adapters.postgres_repositories import (PostgresMerchantRepository,
                                                        PostgresPaymentRepository)
        return PostgresPaymentRepository(s.database_url), PostgresMerchantRepository(s.database_url)
    return SqlitePaymentRepository(s.database_path), SqliteMerchantRepository(s.database_path)


def build_container(s: Settings | None = None) -> Container:
    s = s or Settings.from_env()
    wallet = build_wallet(s)
    payment_repo, merchant_repo = build_repositories(s)
    service = PaymentService(
        payments=payment_repo,
        verifier=CustomerVerifier(wallet),
        data_provider=HttpCustomerDataClient(),
        balance_checker=BalanceChecker(wallet, FixedFeePolicy(s.fee_reserve_sats if s.wallet_backend == "bitcoin" else 0)),
        transfers=wallet,
        required_confirmations=s.required_confirmations,
    )
    return Container(s, MerchantAuthenticator(merchant_repo), service, ReceiptGenerator())
