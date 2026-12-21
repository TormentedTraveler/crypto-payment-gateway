"""Composition root: the ONLY place where concrete classes are chosen and injected."""
from __future__ import annotations

from dataclasses import dataclass

from app.adapters.bitcoin_core_wallet import BitcoinCoreWallet, RegtestFaucet
from app.adapters.mock_wallet import MockWallet
from app.adapters.sqlite_repositories import (SqliteCustomerRepository, SqliteMerchantRepository,
                                              SqlitePaymentRepository, SqliteSessionRepository)
from app.config import Settings
from app.services.accounts import AccountService
from app.services.components import (BalanceChecker, CustomerRegistry, CustomerVerifier,
                                     FaucetService, FixedFeePolicy, MerchantAuthenticator,
                                     ReceiptGenerator)
from app.services.payment_service import PaymentService


@dataclass
class Container:
    settings: Settings
    auth: MerchantAuthenticator
    accounts: AccountService
    customers: CustomerRegistry
    payments: PaymentService
    receipts: ReceiptGenerator
    faucet: FaucetService
    wallet: object  # balances shown in the UI


def build_wallet(s: Settings):
    """Returns (wallet, faucet or None)."""
    if s.wallet_backend == "bitcoin":
        w = BitcoinCoreWallet(s.bitcoin_rpc_url, s.bitcoin_rpc_user, s.bitcoin_rpc_password)
        return w, (RegtestFaucet(w) if s.enable_faucet else None)
    if s.wallet_backend != "mock":
        raise ValueError(f"WALLET_BACKEND must be 'bitcoin' or 'mock', got '{s.wallet_backend}'")
    w = MockWallet(fee=0, auto_confirmations=s.mock_auto_confirmations)
    return w, (w if s.enable_faucet else None)


def build_repositories(s: Settings):
    """Choose the storage adapter. Nothing else in the app knows which database is used."""
    if s.database_url:
        from app.adapters.postgres_repositories import (PostgresCustomerRepository,
                                                        PostgresMerchantRepository,
                                                        PostgresPaymentRepository,
                                                        PostgresSessionRepository)
        return (PostgresPaymentRepository(s.database_url), PostgresMerchantRepository(s.database_url),
                PostgresCustomerRepository(s.database_url), PostgresSessionRepository(s.database_url))
    return (SqlitePaymentRepository(s.database_path), SqliteMerchantRepository(s.database_path),
            SqliteCustomerRepository(s.database_path), SqliteSessionRepository(s.database_path))


def build_container(s: Settings | None = None) -> Container:
    s = s or Settings.from_env()
    wallet, faucet = build_wallet(s)
    payment_repo, merchant_repo, customer_repo, session_repo = build_repositories(s)
    if isinstance(wallet, MockWallet):
        # the mock keeps wallets in memory: recreate them (empty) for customers stored earlier
        for c in customer_repo.list_all():
            wallet.create_wallet(c.id)
    customers = CustomerRegistry(customer_repo, wallet)
    fee = s.fee_reserve_sats if s.wallet_backend == "bitcoin" else 0
    service = PaymentService(
        payments=payment_repo,
        verifier=CustomerVerifier(customers, wallet),
        balance_checker=BalanceChecker(wallet, FixedFeePolicy(fee)),
        transfers=wallet,
        required_confirmations=s.required_confirmations,
    )
    auth = MerchantAuthenticator(merchant_repo, wallet)
    accounts = AccountService(merchant_repo, session_repo, auth, allow_signup=s.allow_signup)
    return Container(s, auth, accounts, customers, service, ReceiptGenerator(),
                     FaucetService(faucet, customers), wallet)
