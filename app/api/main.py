"""HTTP layer only: parse, authenticate, call the service, map results to HTTP."""
from __future__ import annotations

import hmac
import logging

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.container import Container, build_container
from app.domain.errors import AuthenticationError, GatewayError, http_status_for
from app.domain.models import Merchant, Payment, PaymentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


class PaymentIn(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    amount: int = Field(gt=0, description="smallest unit, e.g. satoshi")
    currency: str = "BTC"
    idempotency_key: str = Field(min_length=8, max_length=100)
    description: str = Field(default="", max_length=255)


class MerchantIn(BaseModel):
    name: str
    callback_url: str
    payout_address: str


def create_app(container: Container | None = None) -> FastAPI:
    c = container or build_container()
    app = FastAPI(title="Payment Gateway Service", version="1.0.0")

    @app.exception_handler(GatewayError)
    async def gateway_error(_: Request, e: GatewayError):
        return JSONResponse({"error": {"code": e.code, "message": e.message}}, status_code=e.http_status)

    def merchant_dep(x_api_key: str | None = Header(default=None)) -> Merchant:
        return c.auth.authenticate(x_api_key)

    def admin_dep(x_admin_token: str | None = Header(default=None)) -> None:
        if not c.settings.admin_token or not hmac.compare_digest(x_admin_token or "", c.settings.admin_token):
            raise AuthenticationError("Admin token required")

    def respond(p: Payment, created: bool = True) -> JSONResponse:
        if p.is_success:
            return JSONResponse(c.receipts.build(p), status_code=201 if created else 200)
        status = http_status_for(p.failure_code) if p.failure_code else 200
        return JSONResponse(c.receipts.build_error(p), status_code=status)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/payments")
    def create_payment(body: PaymentIn, merchant: Merchant = Depends(merchant_dep)):
        payment, created = c.payments.create_payment(merchant, PaymentRequest(**body.model_dump()))
        return respond(payment, created)

    @app.get("/payments/{payment_id}")
    def get_payment(payment_id: str, merchant: Merchant = Depends(merchant_dep)):
        return respond(c.payments.get_payment(merchant, payment_id), created=False)

    @app.post("/admin/merchants", status_code=201, dependencies=[Depends(admin_dep)])
    def register_merchant(body: MerchantIn):
        m, api_key = c.auth.register(body.name, body.callback_url, body.payout_address)
        return {"merchant_id": m.id, "api_key": api_key, "note": "store the key now, it is shown once"}

    return app


app = create_app()
