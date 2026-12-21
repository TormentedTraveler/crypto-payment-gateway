"""Domain errors. Every error carries a stable machine-readable code."""
from __future__ import annotations

from typing import Dict, Type


class GatewayError(Exception):
    code = "GATEWAY_ERROR"
    http_status = 400
    registry: Dict[str, Type["GatewayError"]] = {}

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        GatewayError.registry[cls.code] = cls

    def __init__(self, message: str = ""):
        super().__init__(message or self.code)
        self.message = message or self.code


def http_status_for(code: str) -> int:
    cls = GatewayError.registry.get(code)
    return cls.http_status if cls else 500


# ---- request / auth errors (no payment is created) ----
class AuthenticationError(GatewayError):
    code, http_status = "UNAUTHORIZED", 401


class InvalidCredentials(GatewayError):
    code, http_status = "INVALID_CREDENTIALS", 401


class CsrfError(GatewayError):
    code, http_status = "CSRF_CHECK_FAILED", 403


class EmailTaken(GatewayError):
    code, http_status = "EMAIL_TAKEN", 409


class TooManyAttempts(GatewayError):
    code, http_status = "TOO_MANY_ATTEMPTS", 429


class ValidationError(GatewayError):
    code, http_status = "VALIDATION_ERROR", 400


class IdempotencyConflict(GatewayError):
    code, http_status = "IDEMPOTENCY_CONFLICT", 409


class PaymentNotFound(GatewayError):
    code, http_status = "PAYMENT_NOT_FOUND", 404


class CustomerAlreadyExists(GatewayError):
    code, http_status = "CUSTOMER_EXISTS", 409


class FeatureDisabled(GatewayError):
    code, http_status = "FEATURE_DISABLED", 403


# ---- payment errors (payment is stored with a final status) ----
class PaymentError(GatewayError):
    code, http_status = "PAYMENT_ERROR", 400
    final_status = "FAILED"  # REJECTED = business refusal, FAILED = technical failure


class CustomerNotFound(PaymentError):
    code, http_status, final_status = "CUSTOMER_NOT_FOUND", 404, "REJECTED"


class WalletNotFound(PaymentError):
    code, http_status, final_status = "WALLET_NOT_FOUND", 404, "REJECTED"


class CustomerInactive(PaymentError):
    code, http_status, final_status = "CUSTOMER_INACTIVE", 403, "REJECTED"


class InsufficientFunds(PaymentError):
    code, http_status, final_status = "INSUFFICIENT_FUNDS", 402, "REJECTED"


class WalletUnavailable(PaymentError):
    code, http_status, final_status = "WALLET_UNAVAILABLE", 503, "FAILED"


class TransferFailed(PaymentError):
    code, http_status, final_status = "TRANSFER_FAILED", 502, "FAILED"


class InternalError(PaymentError):
    code, http_status, final_status = "INTERNAL_ERROR", 500, "FAILED"


class DuplicatePayment(Exception):
    """Raised by the repository when (merchant, idempotency_key) already exists."""


class DuplicateEmail(Exception):
    """Raised by the repository when the merchant email is already registered."""


class DuplicateCustomer(Exception):
    """Raised by the repository when the customer id is already taken."""
