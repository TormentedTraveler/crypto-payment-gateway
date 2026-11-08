"""Orchestrates the payment flow. Depends only on ports (abstractions)."""
from __future__ import annotations

import logging
import time
from typing import Callable, Tuple

from app.domain.errors import (DuplicatePayment, GatewayError, IdempotencyConflict, InternalError,
                               MerchantDataUnavailable, PaymentError, ValidationError)
from app.domain.models import Merchant, Payment, PaymentRequest, PaymentStatus as S
from app.ports import CustomerDataProvider, PaymentRepository, TransferExecutor
from app.services.components import BalanceChecker, CustomerVerifier, KeyedLocks

log = logging.getLogger("payments")


class PaymentService:
    def __init__(self, payments: PaymentRepository, verifier: CustomerVerifier,
                 data_provider: CustomerDataProvider, balance_checker: BalanceChecker,
                 transfers: TransferExecutor, required_confirmations: int = 1,
                 supported_currencies=("BTC",), data_retries: int = 3,
                 sleep: Callable[[float], None] = time.sleep):
        self._payments, self._verifier, self._data = payments, verifier, data_provider
        self._balance, self._transfers = balance_checker, transfers
        self._required = required_confirmations
        self._currencies = set(supported_currencies)
        self._retries, self._sleep = data_retries, sleep
        self._locks = KeyedLocks()

    # ------------------------------------------------------------------ public
    def create_payment(self, merchant: Merchant, req: PaymentRequest) -> Tuple[Payment, bool]:
        """Returns (payment, created). created=False means an idempotent replay."""
        self._validate(req)
        existing = self._payments.get_by_idempotency(merchant.id, req.idempotency_key)
        if existing:
            return self._replay(existing, req), False

        payment = Payment.new(merchant.id, req)
        try:
            self._payments.add(payment)
        except DuplicatePayment:  # lost a race with a concurrent identical request
            existing = self._payments.get_by_idempotency(merchant.id, req.idempotency_key)
            return self._replay(existing, req), False

        with self._locks.lock(req.customer_id):
            try:
                self._run(payment, merchant)
            except PaymentError as e:
                self._fail(payment, e)
            except Exception:
                log.exception("unexpected error in payment %s", payment.id)
                self._fail(payment, InternalError("Unexpected internal error"))
        return payment, True

    def get_payment(self, merchant: Merchant, payment_id: str) -> Payment:
        from app.domain.errors import PaymentNotFound
        p = self._payments.get(payment_id)
        if not p or p.merchant_id != merchant.id:
            raise PaymentNotFound(payment_id)
        return self.refresh(p)

    def refresh(self, p: Payment) -> Payment:
        """Promote PENDING_CONFIRMATION -> COMPLETED once the network confirms the transfer."""
        if p.status == S.PENDING_CONFIRMATION and p.tx_id:
            try:
                confirmations = self._transfers.get_confirmations(p.customer_id, p.tx_id)
            except GatewayError:
                return p
            if confirmations >= self._required:
                self._step(p, S.COMPLETED)
        return p

    # ----------------------------------------------------------------- private
    def _run(self, p: Payment, merchant: Merchant) -> None:
        self._verifier.verify_wallet(p.customer_id)                        # 1. wallet exists?
        self._step(p, S.CUSTOMER_VERIFIED)

        data = self._fetch_customer_data(merchant, p.customer_id)          # 2. data from merchant
        self._verifier.validate_data(data, p.customer_id)
        self._step(p, S.CUSTOMER_DATA_RECEIVED)

        self._balance.ensure_sufficient(p.customer_id, p.amount)           # 3. second wallet call
        self._step(p, S.BALANCE_CONFIRMED)

        p.tx_id = self._transfers.transfer(p.customer_id, merchant.payout_address, p.amount)
        self._step(p, S.PENDING_CONFIRMATION)                              # 4. money moved
        self.refresh(p)                                                    # 5. completed if enough confirmations

    def _fetch_customer_data(self, merchant: Merchant, customer_id: str) -> dict:
        last: Exception | None = None
        for attempt in range(1, self._retries + 1):
            try:
                return self._data.fetch(merchant, customer_id)
            except MerchantDataUnavailable as e:
                last = e
                if attempt < self._retries:
                    self._sleep(0.3 * attempt)
        raise last  # type: ignore[misc]

    def _step(self, p: Payment, status: S) -> None:
        p.transition(status)
        self._payments.update(p)

    def _fail(self, p: Payment, err: PaymentError) -> None:
        p.fail(err.code, err.message, S(err.final_status))
        self._payments.update(p)

    def _validate(self, req: PaymentRequest) -> None:
        if req.amount <= 0:
            raise ValidationError("amount must be a positive integer (smallest unit)")
        if req.currency not in self._currencies:
            raise ValidationError(f"unsupported currency '{req.currency}'")
        if not req.customer_id or not req.idempotency_key:
            raise ValidationError("customer_id and idempotency_key are required")

    @staticmethod
    def _replay(existing: Payment, req: PaymentRequest) -> Payment:
        if (existing.customer_id, existing.amount, existing.currency) != \
           (req.customer_id, req.amount, req.currency):
            raise IdempotencyConflict("idempotency_key was already used with different parameters")
        return existing
