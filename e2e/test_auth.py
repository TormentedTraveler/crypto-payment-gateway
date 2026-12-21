"""TC-01..TC-04: account sign-up, sign-in and the browser session."""
from e2e.conftest import PASSWORD, unique
from e2e.pages.auth_page import AuthPage
from e2e.pages.dashboard_page import DashboardPage


def test_tc01_sign_up_creates_account_and_opens_dashboard(driver, base_url, api, steps):
    """Sign up creates an account and opens the dashboard"""
    auth = AuthPage(driver, base_url).open_signup()
    name, email = unique("Coffee Shop"), f"{unique('owner')}@example.com"
    steps.step("Sign-up page opened")

    auth.sign_up(name, email, PASSWORD)
    dash = DashboardPage(driver, base_url).wait_loaded()
    assert dash.current_path() == "/dashboard"
    assert dash.merchant_name() == name
    assert dash.is_displayed("welcome-banner")
    assert dash.is_displayed("getting-started")
    steps.step("Account created, overview with welcome banner")

    # the session lives in an HttpOnly cookie: page scripts cannot read it
    assert "pgs_session" not in driver.execute_script("return document.cookie")
    assert any(c["name"] == "pgs_session" and c["httpOnly"] for c in driver.get_cookies())
    steps.step("Session cookie is HttpOnly")


def test_tc02_sign_up_refuses_taken_email_and_weak_password(driver, base_url, merchant, steps):
    """Sign-up refuses a taken email and a weak password"""
    auth = AuthPage(driver, base_url).open_signup()
    auth.sign_up(unique("Copycat"), merchant["email"], PASSWORD)
    assert "already exists" in auth.wait_text("signup-error", "already exists")
    steps.step("Taken email refused")

    auth.sign_up(unique("Weak"), f"{unique('weak')}@example.com", "short")
    assert "at least 8 characters" in auth.wait_text("signup-error", "at least 8")
    assert auth.current_path() == "/signup"
    steps.step("Short password refused, still on sign-up")


def test_tc03_wrong_password_is_refused_with_generic_message(driver, base_url, merchant, steps):
    """Wrong password is refused with a generic message"""
    auth = AuthPage(driver, base_url).open_login()
    auth.log_in(merchant["email"], "wrong-password-123")
    wrong_pw = auth.wait_text("login-error", "Incorrect")
    steps.step("Wrong password refused")

    auth.log_in(f"{unique('nobody')}@example.com", "wrong-password-123")
    auth.wait_text("login-error", "Incorrect")
    # same message for an unknown email: the form does not reveal which accounts exist
    assert auth.login_error() == wrong_pw
    assert not auth.is_displayed("app-view")
    steps.step("Unknown email gets the same message")


def test_tc04_session_survives_reload_and_logout_ends_it(driver, base_url, merchant, steps):
    """Session survives a reload, logout ends it"""
    AuthPage(driver, base_url).open_login().log_in(merchant["email"], merchant["password"])
    dash = DashboardPage(driver, base_url).wait_loaded()
    steps.step("Signed in with email and password")

    driver.refresh()
    assert dash.wait_loaded().merchant_name() == merchant["name"]
    steps.step("Still signed in after reload")

    dash.logout()
    steps.step("Logged out, sign-in page shown")

    dash.open("/dashboard/customers")        # protected pages send you back to sign-in
    dash.wait_path("/login")
    AuthPage(driver, base_url).visible("login-form")
    assert not dash.is_displayed("app-view")
    steps.step("Protected page redirects to sign-in")
