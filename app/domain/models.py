"""Domain entities and the payment state machine. No I/O here."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PaymentStatus(str, Enum):
    CREATED = "CREATED"
    CUSTOMER_VERIFIED = "CUSTOMER_VERIFIED"
    CUSTOMER_DATA_RECEIVED = "CUSTOMER_DATA_RECEIVED"  # legacy (merchant-callback flow), never entered now
    BALANCE_CONFIRMED = "BALANCE_CONFIRMED"
    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


S = PaymentStatus
TERMINAL = {S.COMPLETED, S.REJECTED, S.FAILED}
SUCCESS = {S.PENDING_CONFIRMATION, S.COMPLETED}

_ALLOWED = {
    S.CREATED: {S.CUSTOMER_VERIFIED, S.REJECTED, S.FAILED},
    S.CUSTOMER_VERIFIED: {S.BALANCE_CONFIRMED, S.REJECTED, S.FAILED},
    S.CUSTOMER_DATA_RECEIVED: {S.FAILED},
    S.BALANCE_CONFIRMED: {S.PENDING_CONFIRMATION, S.FAILED},
    S.PENDING_CONFIRMATION: {S.COMPLETED, S.FAILED},
    S.COMPLETED: set(),
    S.REJECTED: set(),
    S.FAILED: set(),
}


class InvalidTransition(Exception):
    pass


IDENTIFIER = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # customer ids double as wallet names


@dataclass
class Merchant:
    id: str
    name: str
    api_key_hash: str
    payout_address: str    # where collected money is sent
    active: bool = True
    email: Optional[str] = None      # dashboard login; None = API-key-only merchant
    password_hash: str = ""          # scrypt, see services.accounts.PasswordHasher


@dataclass
class Session:
    """A signed-in dashboard session. Only the SHA-256 of the cookie token is stored."""
    token_hash: str
    merchant_id: str
    expires_at: int        # unix seconds


@dataclass
class Customer:
    """A merchant's customer, kept by the gateway itself (no callback to the merchant)."""
    id: str                # globally unique; the wallet is named after it
    merchant_id: str       # the only merchant allowed to charge this customer
    name: str
    email: str = ""
    active: bool = True
    created_at: str = field(default_factory=utcnow)


@dataclass
class PaymentRequest:
    customer_id: str
    amount: int            # smallest unit (satoshi) - never floats
    currency: str
    idempotency_key: str
    description: str = ""


@dataclass
class Payment:
    id: str
    merchant_id: str
    customer_id: str
    amount: int
    currency: str
    description: str
    idempotency_key: str
    status: PaymentStatus = S.CREATED
    tx_id: Optional[str] = None
    failure_code: Optional[str] = None
    failure_message: Optional[str] = None
    created_at: str = field(default_factory=utcnow)
    updated_at: str = field(default_factory=utcnow)

    @classmethod
    def new(cls, merchant_id: str, req: PaymentRequest) -> "Payment":
        return cls(id=str(uuid.uuid4()), merchant_id=merchant_id,
                   customer_id=req.customer_id, amount=req.amount,
                   currency=req.currency, description=req.description,
                   idempotency_key=req.idempotency_key)

    def transition(self, new: PaymentStatus) -> None:
        if new not in _ALLOWED[self.status]:
            raise InvalidTransition(f"{self.status.value} -> {new.value} is not allowed")
        self.status = new
        self.updated_at = utcnow()

    def fail(self, code: str, message: str, final: PaymentStatus) -> None:
        try:
            self.transition(final)
        except InvalidTransition:
            self.transition(S.FAILED)
        self.failure_code, self.failure_message = code, message

    @property
    def is_success(self) -> bool:
        return self.status in SUCCESS
