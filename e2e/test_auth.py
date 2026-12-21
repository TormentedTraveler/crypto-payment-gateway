"""TC-01..TC-04: account sign-up, sign-in and the browser session."""
from e2e.conftest import PASSWORD, unique
from e2e.pages.auth_page import AuthPage
from e2e.pages.dashboard_page import DashboardPage


def test_tc01_sign_up_creates_account_and_opens_dashboard(driver, base_url, api):
    auth = AuthPage(driver, base_url).open_signup()
    name, email = unique("Coffee Shop"), f"{unique('owner')}@example.com"
    auth.sign_up(name, email, PASSWORD)

    dash = DashboardPage(driver, base_url).wait_loaded()
    assert dash.current_path() == "/dashboard"
    assert dash.merchant_name() == name
    assert dash.is_displayed("welcome-banner")
    assert dash.is_displayed("getting-started")
    # the session lives in an HttpOnly cookie: page scripts cannot read it
    assert "pgs_session" not in driver.execute_script("return document.cookie")
    assert any(c["name"] == "pgs_session" and c["httpOnly"] for c in driver.get_cookies())


def test_tc02_sign_up_refuses_taken_email_and_weak_password(driver, base_url, merchant):
    auth = AuthPage(driver, base_url).open_signup()
    auth.sign_up(unique("Copycat"), merchant["email"], PASSWORD)
    assert "already exists" in auth.wait_text("signup-error", "already exists")

    auth.sign_up(unique("Weak"), f"{unique('weak')}@example.com", "short")
    assert "at least 8 characters" in auth.wait_text("signup-error", "at least 8")
    assert auth.current_path() == "/signup"


def test_tc03_wrong_password_is_refused_with_generic_message(driver, base_url, merchant):
    auth = AuthPage(driver, base_url).open_login()
    auth.log_in(merchant["email"], "wrong-password-123")
    wrong_pw = auth.wait_text("login-error", "Incorrect")

    auth.log_in(f"{unique('nobody')}@example.com", "wrong-password-123")
    auth.wait_text("login-error", "Incorrect")
    # same message for an unknown email: the form does not reveal which accounts exist
    assert auth.login_error() == wrong_pw
    assert not auth.is_displayed("app-view")


def test_tc04_session_survives_reload_and_logout_ends_it(driver, base_url, merchant):
    AuthPage(driver, base_url).open_login().log_in(merchant["email"], merchant["password"])
    dash = DashboardPage(driver, base_url).wait_loaded()

    driver.refresh()
    assert dash.wait_loaded().merchant_name() == merchant["name"]

    dash.logout()
    dash.open("/dashboard/customers")        # protected pages send you back to sign-in
    dash.wait_path("/login")
    AuthPage(driver, base_url).visible("login-form")
    assert not dash.is_displayed("app-view")
