"""Orchestrates the payment flow. Depends only on ports (abstractions)."""
from __future__ import annotations

import logging
from typing import List, Tuple

from app.domain.errors import (DuplicatePayment, GatewayError, IdempotencyConflict, InternalError,
                               PaymentError, PaymentNotFound, ValidationError)
from app.domain.models import Merchant, Payment, PaymentRequest, PaymentStatus as S
from app.ports import PaymentRepository, TransferExecutor
from app.services.components import BalanceChecker, CustomerVerifier, KeyedLocks

log = logging.getLogger("payments")

MAX_AMOUNT = 21_000_000 * 100_000_000  # every bitcoin that will ever exist, in satoshi


class PaymentService:
    def __init__(self, payments: PaymentRepository, verifier: CustomerVerifier,
                 balance_checker: BalanceChecker, transfers: TransferExecutor,
                 required_confirmations: int = 1, supported_currencies=("BTC",)):
        self._payments, self._verifier = payments, verifier
        self._balance, self._transfers = balance_checker, transfers
        self._required = required_confirmations
        self._currencies = set(supported_currencies)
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
        p = self._payments.get(payment_id)
        if not p or p.merchant_id != merchant.id:
            raise PaymentNotFound(payment_id)
        return self.refresh(p)

    def list_payments(self, merchant: Merchant, limit: int = 50) -> List[Payment]:
        return [self.refresh(p) for p in self._payments.list_by_merchant(merchant.id, limit)]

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
        self._verifier.verify(merchant, p.customer_id)       # 1. known, active, has a wallet
        self._step(p, S.CUSTOMER_VERIFIED)

        self._balance.ensure_sufficient(p.customer_id, p.amount)  # 2. enough funds (+ fee)
        self._step(p, S.BALANCE_CONFIRMED)

        p.tx_id = self._transfers.transfer(p.customer_id, merchant.payout_address, p.amount)
        self._step(p, S.PENDING_CONFIRMATION)                 # 3. money moved
        self.refresh(p)                                       # 4. completed if confirmed already

    def _step(self, p: Payment, status: S) -> None:
        p.transition(status)
        self._payments.update(p)

    def _fail(self, p: Payment, err: PaymentError) -> None:
        p.fail(err.code, err.message, S(err.final_status))
        self._payments.update(p)

    def _validate(self, req: PaymentRequest) -> None:
        if not isinstance(req.amount, int) or not 0 < req.amount <= MAX_AMOUNT:
            raise ValidationError("amount must be a positive integer number of satoshi")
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
