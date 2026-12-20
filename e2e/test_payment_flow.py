"""TC-10..TC-17: the payment sequence flow
   merchant -> authenticate -> customer & wallet verified -> balance confirmed -> transfer -> receipt
   -> confirmation on chain."""
import pytest

from e2e.conftest import assert_charged, unique
from e2e.pages.auth_page import AuthPage
from e2e.pages.dashboard_page import DashboardPage


@pytest.fixture
def dash(driver, base_url, merchant) -> DashboardPage:
    AuthPage(driver, base_url).open().sign_in(merchant["api_key"])
    return DashboardPage(driver, base_url).wait_loaded()


def test_tc10_full_sequence_flow_end_to_end(driver, base_url, admin_token, api):
    """Everything through the UI: register -> sign in -> add customer -> fund -> pay -> confirm."""
    auth = AuthPage(driver, base_url).open()
    auth.register(admin_token, unique("E2E Store"))
    key = auth.registered_api_key()
    auth.use_new_key()
    dash = DashboardPage(driver, base_url).wait_loaded()

    cid = unique("buyer")
    dash.add_customer(cid, "Bob Buyer")
    dash.customer_row(cid)
    dash.fund(cid, 100_000)
    dash.wait_customer_balance(cid, 100_000)

    dash.pay(cid, 30_000, description="Order #1")
    payment_id = dash.wait_receipt_for_new_payment()
    r = dash.receipt()
    assert r["status"] == "PENDING_CONFIRMATION"
    assert r["customer"] == cid
    assert r["amount"].startswith("30000 sat")
    assert r["tx"] not in ("", "—")
    assert r["replay"] == "No"
    steps = dash.flow_steps()
    assert [steps[s] for s in ("CREATED", "CUSTOMER_VERIFIED", "BALANCE_CONFIRMED",
                               "PENDING_CONFIRMATION")] == ["done"] * 4
    assert steps["COMPLETED"] == "todo"
    assert_charged(api.balance(key, cid), 70_000)

    dash.mine_block()
    dash.wait_receipt_status("COMPLETED")
    assert dash.flow_steps()["COMPLETED"] == "done"

    row = dash.wait_payment_listed(payment_id)
    assert (row.customer_id, row.amount, row.status) == (cid, "30000", "COMPLETED")


def test_tc11_insufficient_funds_is_rejected_and_nothing_moves(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"], fund=1_000)
    dash.pay(cid, 50_000)
    dash.wait_receipt_for_new_payment()

    r = dash.receipt()
    assert r["status"] == "REJECTED"
    assert r["error"].startswith("INSUFFICIENT_FUNDS")
    steps = dash.flow_steps()
    assert (steps["CUSTOMER_VERIFIED"], steps["BALANCE_CONFIRMED"]) == ("done", "failed")
    assert api.customer(merchant["api_key"], cid)["balance"] == 1_000


def test_tc12_inactive_customer_is_rejected(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"], fund=100_000, active=False)
    dash.pay(cid, 10_000)
    dash.wait_receipt_for_new_payment()

    r = dash.receipt()
    assert (r["status"], r["error"].split(":")[0]) == ("REJECTED", "CUSTOMER_INACTIVE")
    assert dash.flow_steps()["CUSTOMER_VERIFIED"] == "failed"
    assert api.customer(merchant["api_key"], cid)["balance"] == 100_000


def test_tc13_same_idempotency_key_returns_same_payment_and_charges_once(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    key = unique("order-idem")

    dash.pay(cid, 20_000, idempotency_key=key)
    first_id = dash.wait_receipt_for_new_payment()
    assert dash.receipt()["replay"] == "No"

    dash.pay(cid, 20_000, idempotency_key=key)   # e.g. the merchant retried after a timeout
    dash.wait_text("receipt-replay", "Yes")
    assert dash.receipt()["payment_id"] == first_id
    assert_charged(api.balance(merchant["api_key"], cid), 80_000)
    assert [p.payment_id for p in dash.payments()].count(first_id) == 1


def test_tc14_reusing_key_with_different_amount_is_a_conflict(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    key = unique("order-conf")
    dash.pay(cid, 20_000, idempotency_key=key)
    dash.wait_receipt_for_new_payment()

    dash.pay(cid, 25_000, idempotency_key=key)
    assert "IDEMPOTENCY_CONFLICT" in dash.wait_text("pay-error", "IDEMPOTENCY_CONFLICT")
    assert_charged(api.balance(merchant["api_key"], cid), 80_000)


@pytest.mark.parametrize("amount", ["0", "-5", "1.5", ""])
def test_tc15_invalid_amount_is_refused_before_sending(dash, api, merchant, amount):
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    dash.pay(cid, amount)
    assert "Amount" in dash.wait_text("pay-error", "Amount")
    assert not dash.is_displayed("receipt")
    assert api.call("GET", "/payments", key=merchant["api_key"])[1] == []


def test_tc16_history_shows_outcomes_and_is_private_per_merchant(dash, api, merchant):
    ok = api.create_customer(merchant["api_key"], fund=100_000)
    poor = api.create_customer(merchant["api_key"], fund=1_000)  # above the bitcoin dust limit
    dash.pay(ok, 5_000)
    good_id = dash.wait_receipt_for_new_payment()
    dash.pay(poor, 5_000)
    bad_id = dash.wait_receipt_for_new_payment(previous_id=good_id)

    rows = {p.payment_id: p for p in dash.payments()}
    assert list(rows)[:2] == [bad_id, good_id], "newest first"
    assert rows[good_id].status in ("PENDING_CONFIRMATION", "COMPLETED")
    assert (rows[bad_id].status, rows[bad_id].reason) == ("REJECTED", "INSUFFICIENT_FUNDS")

    other = api.register_merchant()
    dash.logout()
    AuthPage(dash.driver, dash.base_url).sign_in(other["api_key"])
    DashboardPage(dash.driver, dash.base_url).wait_loaded()
    assert dash.payments() == []


def test_tc17_each_payment_gets_a_fresh_idempotency_key(dash, api, merchant):
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    dash.go("pay")
    first_key = dash.idempotency_key()
    assert len(first_key) >= 8

    dash.pay(cid, 1_000)
    first_id = dash.wait_receipt_for_new_payment()
    second_key = dash.idempotency_key()
    assert second_key != first_key

    dash.pay(cid, 1_000)
    second_id = dash.wait_receipt_for_new_payment(previous_id=first_id)
    assert second_id != first_id
    assert_charged(api.balance(merchant["api_key"], cid), 98_000)
