"""TC-05..TC-09: customer management and wallet funding."""
from urllib.parse import quote

import pytest

from e2e.conftest import unique
from e2e.pages.auth_page import AuthPage
from e2e.pages.dashboard_page import DashboardPage


@pytest.fixture
def dash(driver, base_url, merchant) -> DashboardPage:
    AuthPage(driver, base_url).open_login().log_in(merchant["email"], merchant["password"])
    d = DashboardPage(driver, base_url).wait_loaded()
    d.nav("customers")
    return d


def test_tc05_add_customer_creates_wallet_with_zero_balance(dash, api, merchant):
    cid = unique("alice")
    dash.add_customer(cid, "Alice Example", "alice@example.com")

    dash.wait_toast(cid)
    dash.gone("customer-modal")
    row = dash.customer_row(cid)
    assert (row.name, row.status, row.balance) == ("Alice Example", "active", 0)
    assert api.customer(merchant["api_key"], cid)["balance"] == 0


def test_tc06_duplicate_customer_id_is_refused(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"])
    dash.add_customer(cid, "Someone Else")
    assert "already exists" in dash.wait_text("customer-error", "already exists")
    assert api.customer(merchant["api_key"], cid)["name"] != "Someone Else"


@pytest.mark.parametrize("bad_id", ["has space", "semi;colon", "slash/id"])
def test_tc07_invalid_customer_id_is_rejected_in_the_form(dash, api, merchant, bad_id):
    dash.add_customer(bad_id, "Bad Id")
    assert "Customer ID" in dash.wait_text("customer-error", "Customer ID")
    status, _ = api.call("GET", f"/customers/{quote(bad_id, safe='')}", key=merchant["api_key"])
    assert status == 404


def test_tc08_faucet_funds_customer_wallet(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"])
    dash.driver.refresh()
    assert dash.faucet_available(cid), "the instance under test must run with ENABLE_FAUCET=true"

    dash.fund(cid, 250_000)
    dash.wait_customer_balance(cid, 250_000)
    assert api.customer(merchant["api_key"], cid)["balance"] == 250_000


def test_tc09_deactivate_and_reactivate_customer(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"])
    dash.driver.refresh()

    dash.toggle_customer(cid)
    dash.wait_customer_status(cid, "inactive")
    assert api.customer(merchant["api_key"], cid)["active"] is False

    dash.toggle_customer(cid)
    dash.wait_customer_status(cid, "active")
    assert api.customer(merchant["api_key"], cid)["active"] is True
