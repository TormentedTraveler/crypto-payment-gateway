"""Selenium fixtures.

By default the suite starts a fresh stack locally:
  FastAPI gateway (mock wallet, faucet on, temporary SQLite)  <-  Next.js dashboard (production build)
The browser only talks to the dashboard; API calls go through its /api proxy, like in production.

Set E2E_BASE_URL (the dashboard URL) and E2E_ADMIN_TOKEN to run against a deployment, e.g. the
droplet; the gateway there needs ENABLE_FAUCET=true.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest
from selenium import webdriver

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
ARTIFACTS = ROOT / "e2e" / "artifacts"
PASSWORD = "e2e-Password-123"


# ------------------------------------------------------------------ servers
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_healthy(url: str, timeout: float = 60) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"{url} did not become healthy")


def _ensure_frontend_build() -> Path:
    server = FRONTEND / ".next" / "standalone" / "server.js"
    if not server.exists() or os.environ.get("E2E_REBUILD") == "1":
        npm = shutil.which("npm") or "npm"
        if not (FRONTEND / "node_modules").exists():
            subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
        subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)
    return server


@pytest.fixture(scope="session")
def admin_token() -> str:
    return os.environ.get("E2E_ADMIN_TOKEN", "e2e-admin-token")


@pytest.fixture(scope="session")
def base_url(admin_token):
    external = os.environ.get("E2E_BASE_URL")
    if external:
        external = external.rstrip("/")
        _wait_healthy(external + "/api/health")
        yield external
        return

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    server_js = _ensure_frontend_build()
    tmp = tempfile.mkdtemp(prefix="pgs-e2e-")
    gw_port, fe_port = _free_port(), _free_port()
    gw_env = {**os.environ, "WALLET_BACKEND": "mock", "ENABLE_FAUCET": "true",
              "MOCK_AUTO_CONFIRMATIONS": "0", "REQUIRED_CONFIRMATIONS": "1", "ALLOW_SIGNUP": "true",
              "ADMIN_TOKEN": admin_token, "DATABASE_URL": "", "DATABASE_PATH": os.path.join(tmp, "e2e.db")}
    fe_env = {**os.environ, "PORT": str(fe_port), "HOSTNAME": "127.0.0.1",
              "GATEWAY_URL": f"http://127.0.0.1:{gw_port}", "NODE_ENV": "production"}
    gw_log = open(ARTIFACTS / "gateway.log", "w")
    fe_log = open(ARTIFACTS / "frontend.log", "w")
    gateway = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.api.main:app",
                                "--host", "127.0.0.1", "--port", str(gw_port)],
                               cwd=ROOT, env=gw_env, stdout=gw_log, stderr=subprocess.STDOUT)
    frontend = subprocess.Popen(["node", str(server_js)], cwd=server_js.parent, env=fe_env,
                                stdout=fe_log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{fe_port}"
    try:
        _wait_healthy(f"http://127.0.0.1:{gw_port}/health")
        _wait_healthy(url + "/api/health")      # dashboard up and its proxy reaches the gateway
        yield url
    finally:
        for proc in (frontend, gateway):
            proc.terminate()
            proc.wait(timeout=10)
        gw_log.close()
        fe_log.close()


# --------------------------------------------------------------------- api
class Api:
    """Direct HTTP calls through the dashboard's /api proxy, used ONLY to arrange preconditions and
    to verify side effects. Every behaviour under test is driven through the browser."""

    def __init__(self, base_url: str, admin_token: str):
        self.base, self.admin = base_url + "/api", admin_token

    def call(self, method, path, body=None, key=None, admin=False):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["X-API-Key"] = key
        if admin:
            headers["X-Admin-Token"] = self.admin
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                return r.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def register_merchant(self, name=None, email=None, password=PASSWORD) -> dict:
        """Admin-created account with a password: {merchant_id, name, email, password, api_key, ...}."""
        name = name or unique("Shop")
        email = email or f"{unique('owner')}@example.com"
        status, body = self.call("POST", "/admin/merchants",
                                 {"name": name, "email": email, "password": password}, admin=True)
        assert status == 201, body
        return body | {"password": password}

    def create_customer(self, key, cid=None, fund=0, active=True) -> str:
        cid = cid or unique("cust")
        status, body = self.call("POST", "/customers", {"customer_id": cid, "name": cid.title()}, key=key)
        assert status == 201, body
        if fund:
            status, body = self.call("POST", f"/customers/{cid}/fund", {"amount": fund}, key=key)
            assert status == 200, body
        if not active:
            self.call("PATCH", f"/customers/{cid}", {"active": False}, key=key)
        return cid

    def customer(self, key, cid) -> dict:
        return self.call("GET", f"/customers/{quote(cid)}", key=key)[1]

    def balance(self, key, cid) -> int:
        return self.customer(key, cid)["balance"]


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def assert_charged(balance: int, expected: int, fee_reserve: int = 10_000) -> None:
    """Mock wallet: exact. Bitcoin regtest: the customer also pays a small network fee."""
    assert expected - fee_reserve <= balance <= expected, f"balance {balance}, expected ~{expected}"


@pytest.fixture(scope="session")
def api(base_url, admin_token) -> Api:
    return Api(base_url, admin_token)


@pytest.fixture
def merchant(api) -> dict:
    """A fresh merchant account with email + password (and its API key for arranging data)."""
    return api.register_merchant()


# ------------------------------------------------------------------ driver
@pytest.fixture
def driver(request):
    browser = os.environ.get("E2E_BROWSER", "chrome").lower()
    headless = os.environ.get("E2E_HEADLESS", "1") != "0"
    if browser == "firefox":
        opts = webdriver.FirefoxOptions()
        if headless:
            opts.add_argument("-headless")
        drv = webdriver.Firefox(options=opts)
    else:
        opts = webdriver.ChromeOptions()
        if headless:
            opts.add_argument("--headless=new")
        for arg in ("--window-size=1440,1000", "--no-sandbox", "--disable-dev-shm-usage"):
            opts.add_argument(arg)
        drv = webdriver.Chrome(options=opts)
    drv.set_window_size(1440, 1000)
    yield drv
    rep = getattr(request.node, "rep_call", None)
    if rep is not None and rep.failed:  # evidence for the test report
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        drv.save_screenshot(str(ARTIFACTS / f"{request.node.name}.png"))
        (ARTIFACTS / f"{request.node.name}.html").write_text(drv.page_source, encoding="utf-8")
    drv.quit()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)
