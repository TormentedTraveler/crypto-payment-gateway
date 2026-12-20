"""TC-01..TC-04: merchant registration, sign in, session."""
from e2e.conftest import unique
from e2e.pages.auth_page import AuthPage
from e2e.pages.dashboard_page import DashboardPage


def test_tc01_register_merchant_and_sign_in_with_new_key(driver, base_url, admin_token, api):
    auth = AuthPage(driver, base_url).open()
    name = unique("Coffee Shop")
    auth.register(admin_token, name)

    key = auth.registered_api_key()
    assert len(key) >= 32
    assert auth.registered_payout_address(), "a payout address is generated when none is given"
    assert api.call("GET", "/merchant/me", key=key)[1]["name"] == name

    auth.use_new_key()
    dash = DashboardPage(driver, base_url).wait_loaded()
    assert dash.merchant_name() == name


def test_tc02_register_with_wrong_admin_token_is_refused(driver, base_url):
    auth = AuthPage(driver, base_url).open()
    auth.register("definitely-wrong-token", unique("Shop"))
    assert "UNAUTHORIZED" in auth.wait_text("register-error", "UNAUTHORIZED")
    assert not auth.is_displayed("register-result")


def test_tc03_sign_in_with_invalid_key_shows_error(driver, base_url):
    auth = AuthPage(driver, base_url).open()
    auth.sign_in("not-a-real-api-key")
    assert "UNAUTHORIZED" in auth.wait_text("login-error", "UNAUTHORIZED")
    assert not auth.is_displayed("app-view")


def test_tc04_session_survives_reload_and_logout_ends_it(driver, base_url, merchant):
    auth = AuthPage(driver, base_url).open()
    auth.sign_in(merchant["api_key"])
    dash = DashboardPage(driver, base_url).wait_loaded()

    driver.refresh()
    assert dash.wait_loaded().merchant_name() == merchant["name"]

    dash.logout()
    driver.refresh()
    AuthPage(driver, base_url).visible("auth-view")
    assert not dash.is_displayed("app-view")
