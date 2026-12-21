"""HTTP contract tests through FastAPI's TestClient (mock wallet, temporary SQLite)."""
import os
import tempfile
import unittest

# importing app.api.main builds a default app: keep its database out of the working folder
os.environ.setdefault("DATABASE_PATH", os.path.join(tempfile.gettempdir(), "pgs-import-test.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app.api.main import create_app  # noqa: E402
from app.config import Settings  # noqa: E402
from app.container import build_container  # noqa: E402

ADMIN = "test-admin-token"


CSRF = {"X-Requested-With": "pgs-dashboard"}


class ApiTest(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.addCleanup(os.unlink, self.db)
        self.settings = Settings(database_path=self.db, admin_token=ADMIN, enable_faucet=True,
                                 wallet_backend="mock", mock_auto_confirmations=0)
        self.client = TestClient(create_app(build_container(self.settings)))
        r = self.client.post("/admin/merchants", json={"name": "ABC"}, headers={"X-Admin-Token": ADMIN})
        self.assertEqual(r.status_code, 201)
        self.key = r.json()["api_key"]
        self.h = {"X-API-Key": self.key}

    def customer(self, cid="alice", fund=100_000):
        r = self.client.post("/customers", json={"customer_id": cid, "name": cid.title()}, headers=self.h)
        self.assertEqual(r.status_code, 201, r.text)
        if fund:
            r = self.client.post(f"/customers/{cid}/fund", json={"amount": fund}, headers=self.h)
            self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def pay(self, cid="alice", amount=30_000, key="order-000001"):
        return self.client.post("/payments", headers=self.h, json={
            "customer_id": cid, "amount": amount, "currency": "BTC", "idempotency_key": key})

    # ------------------------------------------------------------------ basics
    def test_health_and_config(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        cfg = self.client.get("/config").json()
        self.assertTrue(cfg["faucet_enabled"] and cfg["signup_enabled"])

    def test_admin_token_required(self):
        for headers in ({}, {"X-Admin-Token": "wrong"}):
            r = self.client.post("/admin/merchants", json={"name": "X"}, headers=headers)
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (401, "UNAUTHORIZED"))

    def test_admin_disabled_when_no_token_configured(self):
        self.settings.admin_token = ""
        r = self.client.post("/admin/merchants", json={"name": "X"}, headers={"X-Admin-Token": ""})
        self.assertEqual(r.status_code, 401)

    def test_api_key_required(self):
        for path in ("/merchant/me", "/customers", "/payments"):
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.client.get(path, headers={"X-API-Key": "nope"}).status_code, 401)
        self.assertEqual(self.client.get("/merchant/me", headers=self.h).json()["name"], "ABC")

    # ---------------------------------------------------------------- customers
    def test_customer_lifecycle(self):
        c = self.customer(fund=0)
        self.assertEqual((c["balance"], c["active"]), (0, True))
        dup = self.client.post("/customers", json={"customer_id": "alice", "name": "A"}, headers=self.h)
        self.assertEqual((dup.status_code, dup.json()["error"]["code"]), (409, "CUSTOMER_EXISTS"))
        r = self.client.patch("/customers/alice", json={"active": False}, headers=self.h)
        self.assertFalse(r.json()["active"])
        self.assertEqual([x["customer_id"] for x in self.client.get("/customers", headers=self.h).json()],
                         ["alice"])
        self.assertEqual(self.client.get("/customers/ghost", headers=self.h).status_code, 404)

    def test_invalid_customer_id_is_400(self):
        r = self.client.post("/customers", json={"customer_id": "bad id!", "name": "X"}, headers=self.h)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "VALIDATION_ERROR"))

    # ----------------------------------------------------------------- payments
    def test_full_sequence_flow(self):
        self.customer()
        r = self.pay()
        self.assertEqual(r.status_code, 201, r.text)
        body = r.json()
        self.assertEqual(body["status"], "PENDING_CONFIRMATION")
        self.assertTrue(body["tx_id"])
        self.assertEqual(self.client.get("/customers/alice", headers=self.h).json()["balance"], 70_000)

        self.assertEqual(self.client.post("/dev/mine", json={"blocks": 1}, headers=self.h).status_code, 200)
        got = self.client.get(f"/payments/{body['payment_id']}", headers=self.h)
        self.assertEqual((got.status_code, got.json()["status"]), (200, "COMPLETED"))
        listed = self.client.get("/payments", headers=self.h).json()
        self.assertEqual([(p["payment_id"], p["status"]) for p in listed], [(body["payment_id"], "COMPLETED")])

    def test_idempotent_replay_is_200_and_charges_once(self):
        self.customer()
        first, second = self.pay(), self.pay()
        self.assertEqual((first.status_code, second.status_code), (201, 200))
        self.assertEqual(first.json()["payment_id"], second.json()["payment_id"])
        self.assertEqual(self.client.get("/customers/alice", headers=self.h).json()["balance"], 70_000)
        conflict = self.pay(amount=1)
        self.assertEqual((conflict.status_code, conflict.json()["error"]["code"]), (409, "IDEMPOTENCY_CONFLICT"))

    def test_rejections_map_to_http_codes(self):
        self.customer("poor", fund=1_000)
        self.customer("idle")
        self.client.patch("/customers/idle", json={"active": False}, headers=self.h)
        cases = [("poor", 402, "INSUFFICIENT_FUNDS"), ("idle", 403, "CUSTOMER_INACTIVE"),
                 ("ghost", 404, "CUSTOMER_NOT_FOUND")]
        for i, (cid, status, code) in enumerate(cases):
            r = self.pay(cid, amount=5_000, key=f"order-rej-{i:04d}")
            self.assertEqual((r.status_code, r.json()["status"], r.json()["error"]["code"]),
                             (status, "REJECTED", code))

    def test_body_validation(self):
        self.customer()
        for amount in (0, -1, 21_000_000 * 100_000_000 + 1):
            self.assertEqual(self.pay(amount=amount).status_code, 400)
        self.assertEqual(self.pay(key="short").status_code, 400)
        r = self.client.post("/payments", headers=self.h, json={
            "customer_id": "alice", "amount": 1, "currency": "DOGE", "idempotency_key": "order-000009"})
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "VALIDATION_ERROR"))

    def test_merchants_are_isolated(self):
        self.customer()
        pid = self.pay().json()["payment_id"]
        r = self.client.post("/admin/merchants", json={"name": "XYZ"}, headers={"X-Admin-Token": ADMIN})
        other = {"X-API-Key": r.json()["api_key"]}
        self.assertEqual(self.client.get(f"/payments/{pid}", headers=other).status_code, 404)
        self.assertEqual(self.client.get("/customers/alice", headers=other).status_code, 404)
        self.assertEqual(self.client.get("/payments", headers=other).json(), [])
        self.assertEqual(self.client.post("/customers/alice/fund", json={"amount": 1_000}, headers=other).status_code, 404)

    def test_faucet_disabled(self):
        self.settings.enable_faucet = False
        client = TestClient(create_app(build_container(self.settings)))
        self.customer(fund=0)
        r = client.post("/customers/alice/fund", json={"amount": 1}, headers=self.h)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "FEATURE_DISABLED"))
        self.assertEqual(client.post("/dev/mine", json={}, headers=self.h).status_code, 403)

    def test_mock_wallets_survive_restart(self):
        self.customer(fund=0)
        restarted = TestClient(create_app(build_container(self.settings)))
        r = restarted.get("/customers/alice", headers=self.h)
        self.assertEqual(r.json()["balance"], 0)  # wallet exists again (empty), customer kept


class SessionApiTest(ApiTest):
    """Dashboard sign-in with email + password and an HttpOnly session cookie."""

    def signup(self, email="owner@example.com", password="longenough", client=None):
        return (client or self.client).post("/auth/signup", headers=CSRF,
                                            json={"name": "Coffee Co", "email": email, "password": password})

    def test_signup_sets_httponly_session_cookie(self):
        r = self.signup()
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["email"], "owner@example.com")
        cookie = r.headers["set-cookie"]
        for part in ("pgs_session=", "HttpOnly", "SameSite=strict", "Path=/"):
            self.assertIn(part.lower(), cookie.lower())
        self.assertEqual(self.client.get("/merchant/me").json()["name"], "Coffee Co")

    def test_login_logout(self):
        self.signup()
        self.client.post("/auth/logout", headers=CSRF)
        self.assertEqual(self.client.get("/merchant/me").status_code, 401)
        bad = self.client.post("/auth/login", headers=CSRF, json={"email": "owner@example.com", "password": "nope-nope"})
        self.assertEqual((bad.status_code, bad.json()["error"]["code"]), (401, "INVALID_CREDENTIALS"))
        ok = self.client.post("/auth/login", headers=CSRF, json={"email": "Owner@Example.com", "password": "longenough"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.client.get("/merchant/me").status_code, 200)

    def test_duplicate_email_and_weak_password(self):
        self.signup()
        other = TestClient(self.client.app)
        r = self.signup(client=other)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "EMAIL_TAKEN"))
        r = self.signup(email="new@example.com", password="short", client=other)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "VALIDATION_ERROR"))

    def test_cookie_writes_need_csrf_header(self):
        self.signup()
        r = self.client.post("/customers", json={"customer_id": "c1", "name": "C"})
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "CSRF_CHECK_FAILED"))
        self.assertEqual(self.client.post("/customers", headers=CSRF, json={"customer_id": "c1", "name": "C"}).status_code, 201)
        self.assertEqual(self.client.get("/customers").status_code, 200)   # reads need no header
        r = self.client.post("/auth/login", json={"email": "owner@example.com", "password": "longenough"})
        self.assertEqual(r.status_code, 403)                                # login too

    def test_full_flow_with_session(self):
        self.signup()
        self.client.post("/customers", headers=CSRF, json={"customer_id": "bob", "name": "Bob"})
        self.client.post("/customers/bob/fund", headers=CSRF, json={"amount": 50_000})
        r = self.client.post("/payments", headers=CSRF, json={
            "customer_id": "bob", "amount": 20_000, "idempotency_key": "order-session-1"})
        self.assertEqual((r.status_code, r.json()["status"]), (201, "PENDING_CONFIRMATION"))

    def test_rotate_api_key_requires_session(self):
        self.assertEqual(self.client.post("/merchant/api-key", headers=self.h).status_code, 401)
        self.signup()
        key = self.client.post("/merchant/api-key", headers=CSRF).json()["api_key"]
        anon = TestClient(self.client.app)
        self.assertEqual(anon.get("/merchant/me", headers={"X-API-Key": key}).json()["email"], "owner@example.com")

    def test_admin_can_create_account_with_password(self):
        r = self.client.post("/admin/merchants", headers={"X-Admin-Token": ADMIN},
                             json={"name": "Shop", "email": "shop@example.com", "password": "longenough"})
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.json()["api_key"])
        ok = self.client.post("/auth/login", headers=CSRF, json={"email": "shop@example.com", "password": "longenough"})
        self.assertEqual(ok.status_code, 200)

    def test_signup_disabled(self):
        self.settings.allow_signup = False
        client = TestClient(create_app(build_container(self.settings)))
        r = self.signup(client=client)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "FEATURE_DISABLED"))


if __name__ == "__main__":
    unittest.main()
