"""TC-10..TC-17 and TC-20: the payment sequence flow
   merchant -> authenticate -> customer & wallet verified -> balance confirmed -> transfer -> receipt
   -> confirmation on chain; plus API-key rotation for server-to-server calls."""
import pytest

from e2e.conftest import PASSWORD, assert_charged, unique
from e2e.pages.auth_page import AuthPage
from e2e.pages.dashboard_page import DashboardPage


@pytest.fixture
def dash(driver, base_url, merchant, steps) -> DashboardPage:
    AuthPage(driver, base_url).open_login().log_in(merchant["email"], merchant["password"])
    d = DashboardPage(driver, base_url).wait_loaded()
    steps.step("Signed in")
    return d


def test_tc10_full_sequence_flow_end_to_end(driver, base_url, api, steps):
    """Full sequence flow, entirely through the UI"""
    AuthPage(driver, base_url).open_signup().sign_up(unique("E2E Store"), f"{unique('e2e')}@example.com", PASSWORD)
    dash = DashboardPage(driver, base_url).wait_loaded()
    steps.step("Signed up, overview shown")
    key = dash.rotate_api_key()              # only to verify balances from the test side

    cid = unique("buyer")
    dash.add_customer(cid, "Bob Buyer")
    dash.customer_row(cid)
    steps.step("Customer added")

    dash.fund(cid, 100_000)
    dash.wait_customer_balance(cid, 100_000)
    steps.step("Wallet funded with 100 000 sat")

    dash.pay(cid, 30_000, description="Order #1")
    payment_id = dash.wait_receipt_for_new_payment()
    r = dash.receipt()
    assert r["status"] == "PENDING_CONFIRMATION"
    assert (r["customer"], r["amount"]) == (cid, 30_000)
    assert r["tx"] not in ("", "—")
    assert r["replay"] == "No"
    timeline = dash.flow_steps()
    assert [timeline[s] for s in ("CREATED", "CUSTOMER_VERIFIED", "BALANCE_CONFIRMED",
                                  "PENDING_CONFIRMATION")] == ["done"] * 4
    assert timeline["COMPLETED"] == "current"          # waiting for the next block
    assert_charged(api.balance(key, cid), 70_000)
    steps.step("Paid 30 000 sat, receipt PENDING_CONFIRMATION")

    dash.mine_block()
    dash.wait_receipt_status("COMPLETED")
    assert dash.flow_steps()["COMPLETED"] == "done"
    assert not dash.is_displayed("mine-btn")
    steps.step("Block mined, payment COMPLETED")

    row = dash.wait_payment_listed(payment_id)
    assert (row.customer_id, row.amount, row.status) == (cid, 30_000, "COMPLETED")
    steps.step("Payment listed as COMPLETED")


def test_tc11_insufficient_funds_is_rejected_and_nothing_moves(dash, api, merchant, steps):
    """Insufficient funds is rejected and nothing moves"""
    cid = api.create_customer(merchant["api_key"], fund=1_000)
    dash.pay(cid, 50_000)
    dash.wait_receipt_for_new_payment()

    r = dash.receipt()
    assert r["status"] == "REJECTED"
    assert r["error"].startswith("INSUFFICIENT_FUNDS")
    timeline = dash.flow_steps()
    assert (timeline["CUSTOMER_VERIFIED"], timeline["BALANCE_CONFIRMED"]) == ("done", "failed")
    assert api.customer(merchant["api_key"], cid)["balance"] == 1_000
    steps.step("50 000 sat from 1 000: REJECTED, balance unchanged")


def test_tc12_inactive_customer_is_rejected(dash, api, merchant, steps):
    """An inactive customer is rejected"""
    cid = api.create_customer(merchant["api_key"], fund=100_000, active=False)
    dash.pay(cid, 10_000)
    dash.wait_receipt_for_new_payment()

    r = dash.receipt()
    assert (r["status"], r["error"].split(":")[0]) == ("REJECTED", "CUSTOMER_INACTIVE")
    assert dash.flow_steps()["CUSTOMER_VERIFIED"] == "failed"
    assert api.customer(merchant["api_key"], cid)["balance"] == 100_000
    steps.step("Inactive customer: REJECTED, balance unchanged")


def test_tc13_same_idempotency_key_returns_same_payment_and_charges_once(dash, api, merchant, steps):
    """The same idempotency key returns the same payment and charges once"""
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    key = unique("order-idem")

    dash.pay(cid, 20_000, idempotency_key=key)
    first_id = dash.wait_receipt_for_new_payment()
    assert dash.receipt()["replay"] == "No"
    steps.step("First payment with key K charged")

    dash.pay(cid, 20_000, idempotency_key=key)   # e.g. the merchant retried after a timeout
    dash.wait_text("receipt-replay", "Yes")
    assert dash.receipt()["payment_id"] == first_id
    assert_charged(api.balance(merchant["api_key"], cid), 80_000)
    steps.step("Retry with K returns the same payment, charged once")

    assert [p.payment_id for p in dash.payments()].count(first_id) == 1
    steps.step("Payment listed once")


def test_tc14_reusing_key_with_different_amount_is_a_conflict(dash, api, merchant, steps):
    """Reusing a key with a different amount is a conflict"""
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    key = unique("order-conf")
    dash.pay(cid, 20_000, idempotency_key=key)
    dash.wait_receipt_for_new_payment()
    steps.step("First payment with key K charged")

    dash.pay(cid, 25_000, idempotency_key=key)
    assert "different payment" in dash.wait_text("pay-error", "different payment")
    assert dash.current_path() == "/dashboard/payments/new"
    assert_charged(api.balance(merchant["api_key"], cid), 80_000)
    steps.step("Same K, other amount: conflict, no second charge")


@pytest.mark.parametrize("amount", ["0", "-5", "1.5", ""])
def test_tc15_invalid_amount_is_refused_before_sending(dash, api, merchant, steps, amount):
    """An invalid amount is refused before sending"""
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    dash.pay(cid, amount)
    assert "Amount" in dash.wait_text("pay-error", "Amount")
    assert not dash.is_displayed("receipt")
    assert api.call("GET", "/payments", key=merchant["api_key"])[1] == []
    steps.step(f"Amount '{amount}' refused, no payment created")


def test_tc16_history_shows_outcomes_and_is_private_per_merchant(dash, api, merchant, steps):
    """History shows outcomes and is private per merchant"""
    ok = api.create_customer(merchant["api_key"], fund=100_000)
    poor = api.create_customer(merchant["api_key"], fund=1_000)  # above the bitcoin dust limit
    dash.pay(ok, 5_000)
    good_id = dash.wait_receipt_for_new_payment()
    dash.pay(poor, 5_000)
    bad_id = dash.wait_receipt_for_new_payment(previous_id=good_id)
    steps.step("Two payments made: one accepted, one rejected")

    rows = {p.payment_id: p for p in dash.payments()}
    assert list(rows)[:2] == [bad_id, good_id], "newest first"
    assert rows[good_id].status in ("PENDING_CONFIRMATION", "COMPLETED")
    assert (rows[bad_id].status, rows[bad_id].reason) == ("REJECTED", "INSUFFICIENT_FUNDS")
    steps.step("History: newest first, outcomes shown")

    other = api.register_merchant()
    dash.logout()
    AuthPage(dash.driver, dash.base_url).log_in(other["email"], other["password"])
    DashboardPage(dash.driver, dash.base_url).wait_loaded()
    assert dash.payments() == []
    assert dash.is_displayed("payments-empty")
    steps.step("Another merchant sees an empty history")

    dash.open(f"/dashboard/payments/{good_id}")    # another merchant's payment, by URL
    assert dash.attr("payment-not-found", "data-code") == "PAYMENT_NOT_FOUND"
    assert not dash.is_displayed("receipt")
    steps.step("First merchant's payment by URL: not found")


def test_tc17_each_payment_gets_a_fresh_idempotency_key(dash, api, merchant, steps):
    """Each payment gets a fresh idempotency key"""
    cid = api.create_customer(merchant["api_key"], fund=100_000)
    dash.open_new_payment()
    first_key = dash.idempotency_key()
    assert len(first_key) >= 8
    steps.step("New payment form with a generated key")

    dash.pay(cid, 1_000)
    first_id = dash.wait_receipt_for_new_payment()
    dash.open_new_payment()
    second_key = dash.idempotency_key()
    assert second_key != first_key
    steps.step("After paying, the form has a new key")

    dash.pay(cid, 1_000)
    second_id = dash.wait_receipt_for_new_payment(previous_id=first_id)
    assert second_id != first_id
    assert_charged(api.balance(merchant["api_key"], cid), 98_000)
    steps.step("Second, separate payment created")


def test_tc20_rotating_api_key_revokes_the_old_one(dash, api, merchant, steps):
    """Rotating the API key revokes the old one"""
    old = merchant["api_key"]
    assert api.call("GET", "/merchant/me", key=old)[0] == 200

    new = dash.rotate_api_key()
    assert len(new) >= 32 and new != old
    assert dash.value("payout-address") == merchant["payout_address"]
    steps.step("New API key shown once on Developers page")

    assert api.call("GET", "/merchant/me", key=new)[1]["merchant_id"] == merchant["merchant_id"]
    assert api.call("GET", "/merchant/me", key=old)[0] == 401
    # the browser session is independent of API keys and keeps working
    dash.nav("customers")
    dash.visible("add-customer-btn")
    steps.step("New key works, old key 401, session unaffected")
