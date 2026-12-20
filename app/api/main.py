"""HTTP layer only: parse, authenticate, call the service, map results to HTTP."""
from __future__ import annotations

import hmac
import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.container import Container, build_container
from app.domain.errors import AuthenticationError, GatewayError, http_status_for
from app.domain.models import Customer, Merchant, Payment, PaymentRequest
from app.services.payment_service import MAX_AMOUNT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
UI_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self'; script-src 'self'; "
                               "img-src 'self' data:; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class PaymentIn(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    amount: int = Field(gt=0, le=MAX_AMOUNT, description="smallest unit, e.g. satoshi")
    currency: str = "BTC"
    idempotency_key: str = Field(min_length=8, max_length=100)
    description: str = Field(default="", max_length=255)


class MerchantIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    payout_address: str = Field(default="", max_length=100, description="empty = gateway generates one")


class CustomerIn(BaseModel):
    customer_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(default="", max_length=254)


class CustomerPatch(BaseModel):
    active: bool


class FundIn(BaseModel):
    amount: int = Field(gt=0)


class MineIn(BaseModel):
    blocks: int = Field(default=1, ge=1, le=10)


def create_app(container: Container | None = None) -> FastAPI:
    c = container or build_container()
    app = FastAPI(title="Payment Gateway Service", version="2.0.0")

    @app.exception_handler(GatewayError)
    async def gateway_error(_: Request, e: GatewayError):
        return JSONResponse({"error": {"code": e.code, "message": e.message}}, status_code=e.http_status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        field = ".".join(str(x) for x in first.get("loc", [])[1:]) or "request"
        return JSONResponse({"error": {"code": "VALIDATION_ERROR",
                                       "message": f"{field}: {first.get('msg', 'invalid')}"}},
                            status_code=400)

    # ------------------------------------------------------------ dependencies
    def merchant_dep(x_api_key: str | None = Header(default=None)) -> Merchant:
        return c.auth.authenticate(x_api_key)

    def admin_dep(x_admin_token: str | None = Header(default=None)) -> None:
        if not c.settings.admin_token or not hmac.compare_digest(x_admin_token or "", c.settings.admin_token):
            raise AuthenticationError("Admin token required")

    # ----------------------------------------------------------------- helpers
    def respond(p: Payment, created: bool = True) -> JSONResponse:
        if p.is_success:
            return JSONResponse(c.receipts.build(p), status_code=201 if created else 200)
        if not p.failure_code:  # still being processed by a concurrent identical request
            return JSONResponse(c.receipts.build(p), status_code=202)
        return JSONResponse(c.receipts.build_error(p), status_code=http_status_for(p.failure_code))

    def customer_view(cu: Customer) -> dict:
        try:
            balance = c.wallet.get_balance(cu.id)
        except GatewayError:
            balance = None  # wallet node down: still list the customer
        return {"customer_id": cu.id, "name": cu.name, "email": cu.email, "active": cu.active,
                "created_at": cu.created_at, "balance": balance}

    # --------------------------------------------------------------- endpoints
    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/config")
    def config():
        return {"currency": "BTC", "wallet_backend": c.settings.wallet_backend,
                "faucet_enabled": c.faucet.enabled,
                "required_confirmations": c.settings.required_confirmations}

    @app.post("/admin/merchants", status_code=201, dependencies=[Depends(admin_dep)])
    def register_merchant(body: MerchantIn):
        m, api_key = c.auth.register(body.name, body.payout_address)
        return {"merchant_id": m.id, "name": m.name, "payout_address": m.payout_address,
                "api_key": api_key, "note": "store the key now, it is shown once"}

    @app.get("/merchant/me")
    def me(merchant: Merchant = Depends(merchant_dep)):
        return {"merchant_id": merchant.id, "name": merchant.name,
                "payout_address": merchant.payout_address}

    @app.post("/customers", status_code=201)
    def create_customer(body: CustomerIn, merchant: Merchant = Depends(merchant_dep)):
        return customer_view(c.customers.create(merchant, body.customer_id, body.name, body.email))

    @app.get("/customers")
    def list_customers(merchant: Merchant = Depends(merchant_dep)):
        return [customer_view(cu) for cu in c.customers.list(merchant)]

    @app.get("/customers/{customer_id}")
    def get_customer(customer_id: str, merchant: Merchant = Depends(merchant_dep)):
        return customer_view(c.customers.get(merchant, customer_id))

    @app.patch("/customers/{customer_id}")
    def patch_customer(customer_id: str, body: CustomerPatch, merchant: Merchant = Depends(merchant_dep)):
        return customer_view(c.customers.set_active(merchant, customer_id, body.active))

    @app.post("/customers/{customer_id}/fund")
    def fund_customer(customer_id: str, body: FundIn, merchant: Merchant = Depends(merchant_dep)):
        tx = c.faucet.fund(merchant, customer_id, body.amount)
        return customer_view(c.customers.get(merchant, customer_id)) | {"funding_tx": tx}

    @app.post("/dev/mine")
    def mine(body: MineIn, _: Merchant = Depends(merchant_dep)):
        return {"mined": c.faucet.mine(body.blocks)}

    @app.post("/payments")
    def create_payment(body: PaymentIn, merchant: Merchant = Depends(merchant_dep)):
        payment, created = c.payments.create_payment(merchant, PaymentRequest(**body.model_dump()))
        return respond(payment, created)

    @app.get("/payments")
    def list_payments(limit: int = Query(default=50, ge=1, le=200),
                      merchant: Merchant = Depends(merchant_dep)):
        return [c.receipts.summary(p) for p in c.payments.list_payments(merchant, limit)]

    @app.get("/payments/{payment_id}")
    def get_payment(payment_id: str, merchant: Merchant = Depends(merchant_dep)):
        return respond(c.payments.get_payment(merchant, payment_id), created=False)

    # ---------------------------------------------------------------------- UI
    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB_DIR / "index.html", headers=UI_HEADERS)

    @app.middleware("http")
    async def ui_security_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers.update(UI_HEADERS)
        return response

    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
    return app


app = create_app()
