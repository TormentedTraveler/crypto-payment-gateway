"""HTTP layer only: parse, authenticate, call the service, map results to HTTP.

Two ways to authenticate:
- people (the Next.js dashboard): email + password -> HttpOnly session cookie
- merchant servers: X-API-Key header
Cookie-authenticated writes must send `X-Requested-With: pgs-dashboard`. A custom header cannot be
sent cross-site without a CORS preflight (which this API never allows), so this blocks CSRF.
"""
from __future__ import annotations

import hmac
import logging

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.container import Container, build_container
from app.domain.errors import AuthenticationError, CsrfError, GatewayError, http_status_for
from app.domain.models import Customer, Merchant, Payment, PaymentRequest
from app.services.accounts import SESSION_TTL
from app.services.payment_service import MAX_AMOUNT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

SESSION_COOKIE = "pgs_session"
CSRF_HEADER_VALUE = "pgs-dashboard"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class PaymentIn(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    amount: int = Field(gt=0, le=MAX_AMOUNT, description="smallest unit, e.g. satoshi")
    currency: str = "BTC"
    idempotency_key: str = Field(min_length=8, max_length=100)
    description: str = Field(default="", max_length=255)


class MerchantIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    payout_address: str = Field(default="", max_length=100, description="empty = gateway generates one")
    email: str = Field(default="", max_length=254, description="optional: enables dashboard sign-in")
    password: str = Field(default="", max_length=128)


class SignupIn(BaseModel):
    name: str = Field(min_length=1, max_length=100, description="business name")
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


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
    app = FastAPI(title="Payment Gateway Service", version="3.0.0")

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
    def check_csrf(request: Request) -> None:
        if request.method not in SAFE_METHODS and \
                request.headers.get("x-requested-with") != CSRF_HEADER_VALUE:
            raise CsrfError("Missing X-Requested-With header")

    def session_merchant(request: Request) -> Merchant:
        merchant = c.accounts.merchant_for_session(request.cookies.get(SESSION_COOKIE))
        check_csrf(request)
        return merchant

    def merchant_dep(request: Request, x_api_key: str | None = Header(default=None)) -> Merchant:
        if x_api_key:
            return c.auth.authenticate(x_api_key)
        if request.cookies.get(SESSION_COOKIE):
            return session_merchant(request)
        raise AuthenticationError("Sign in, or send an X-API-Key header")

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

    def merchant_view(m: Merchant) -> dict:
        return {"merchant_id": m.id, "name": m.name, "email": m.email, "payout_address": m.payout_address}

    def set_session(response: Response, token: str) -> None:
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TTL, httponly=True,
                            samesite="strict", secure=c.settings.cookie_secure, path="/")

    # --------------------------------------------------------------- endpoints
    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/config")
    def config():
        return {"currency": "BTC", "wallet_backend": c.settings.wallet_backend,
                "faucet_enabled": c.faucet.enabled, "signup_enabled": c.accounts.allow_signup,
                "required_confirmations": c.settings.required_confirmations}

    # ---- accounts (dashboard)
    @app.post("/auth/signup", status_code=201)
    def signup(body: SignupIn, request: Request, response: Response):
        check_csrf(request)
        merchant, token = c.accounts.signup(body.name, body.email, body.password)
        set_session(response, token)
        return merchant_view(merchant)

    @app.post("/auth/login")
    def login(body: LoginIn, request: Request, response: Response):
        check_csrf(request)
        merchant, token = c.accounts.login(body.email, body.password)
        set_session(response, token)
        return merchant_view(merchant)

    @app.post("/auth/logout", status_code=204)
    def logout(request: Request, response: Response):
        check_csrf(request)
        c.accounts.logout(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")

    @app.get("/merchant/me")
    def me(merchant: Merchant = Depends(merchant_dep)):
        return merchant_view(merchant)

    @app.post("/merchant/api-key")
    def rotate_api_key(merchant: Merchant = Depends(session_merchant)):
        """Signed-in people only (not API keys): issue a new key, the old one stops working."""
        return {"api_key": c.accounts.rotate_api_key(merchant),
                "note": "store the key now, it is shown once"}

    # ---- admin
    @app.post("/admin/merchants", status_code=201, dependencies=[Depends(admin_dep)])
    def register_merchant(body: MerchantIn):
        if body.email or body.password:
            m, api_key = c.accounts.create_account(body.name, body.email, body.password, body.payout_address)
        else:
            m, api_key = c.auth.register(body.name, body.payout_address)
        return merchant_view(m) | {"api_key": api_key, "note": "store the key now, it is shown once"}

    # ---- customers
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

    # ---- payments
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

    return app


app = create_app()
