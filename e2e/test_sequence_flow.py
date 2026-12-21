"""Sequence-flow automation: walks docs/SEQUENCE_FLOW.md message by message in the browser.

TC-18 follows the happy path through all three diagrams (onboarding, payment, confirmation).
TC-19 takes each `alt` branch of the payment diagram that can be produced from the UI.

Every step saves a screenshot to e2e/artifacts/sequence/<test>/, so a run documents the flow.
Run just this file:  pytest e2e/test_sequence_flow.py -v -s      (-s prints the step log)
Watch it:            E2E_HEADLESS=0 pytest e2e/test_sequence_flow.py -v -s
"""
from __future__ import annotations

import re

import pytest

from e2e.conftest import ARTIFACTS, PASSWORD, assert_charged, unique
from e2e.pages.auth_page import AuthPage
from e2e.pages.dashboard_page import DashboardPage

PAYMENT_STEPS = ("CREATED", "CUSTOMER_VERIFIED", "BALANCE_CONFIRMED", "PENDING_CONFIRMATION", "COMPLETED")


class FlowRecorder:
    """Numbers the steps, prints them and keeps a screenshot of each one as evidence."""

    def __init__(self, driver, test_name: str):
        self.driver, self.n = driver, 0
        self.dir = ARTIFACTS / "sequence" / re.sub(r"[^\w-]", "_", test_name)
        self.dir.mkdir(parents=True, exist_ok=True)
        for old in self.dir.glob("*.png"):
            old.unlink()

    def step(self, title: str, messages: str) -> None:
        """Call AFTER the step's assertions passed: the screenshot shows the verified state."""
        self.n += 1
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        self.driver.save_screenshot(str(self.dir / f"{self.n:02d}-{slug}.png"))
        print(f"  step {self.n}: {title:<45} [{messages}]  OK")


@pytest.fixture
def flow(driver, request) -> FlowRecorder:
    print()
    return FlowRecorder(driver, request.node.name)


def test_tc18_sequence_flow_step_by_step(driver, base_url, api, flow):
    auth = AuthPage(driver, base_url).open_signup()

    # ---------------------------------------------------- diagram 1: onboarding
    shop, email = unique("Sequence Shop"), f"{unique('seq')}@example.com"
    auth.sign_up(shop, email, PASSWORD)
    dash = DashboardPage(driver, base_url).wait_loaded()
    assert dash.merchant_name() == shop
    assert any(c["name"] == "pgs_session" and c["httpOnly"] for c in driver.get_cookies())
    flow.step("Merchant signs up, session started", "onboarding 1-5")

    dash.logout()
    auth.log_in(email, PASSWORD)
    dash.wait_loaded()
    assert dash.merchant_name() == shop
    flow.step("Merchant signs in with password", "onboarding 6-8")

    key = dash.rotate_api_key()          # server-to-server credential; the test uses it to verify
    assert api.call("GET", "/merchant/me", key=key)[1]["email"] == email
    flow.step("API key issued on Developers page", "onboarding 9-11")

    cid = unique("customer")
    dash.add_customer(cid, "Sequence Customer", "seq@example.com")
    row = dash.customer_row(cid)
    assert (row.status, row.balance) == ("active", 0)
    assert api.customer(key, cid)["balance"] == 0          # the wallet exists in the node
    flow.step("Customer added, wallet created", "onboarding 12-16")

    dash.fund(cid, 200_000)
    dash.wait_customer_balance(cid, 200_000)
    flow.step("Wallet funded by faucet", "onboarding 17-20")

    # ------------------------------------------------------- diagram 2: payment
    dash.pay(cid, 45_000, description="Sequence flow order")
    payment_id = dash.wait_receipt_for_new_payment()
    status, server_view = api.call("GET", f"/payments/{payment_id}", key=key)
    assert status == 200 and server_view["customer_id"] == cid
    flow.step("Payment request accepted and stored", "payment 1-4, 7")

    steps = dash.flow_steps()
    assert steps["CREATED"] == steps["CUSTOMER_VERIFIED"] == steps["BALANCE_CONFIRMED"] == "done"
    flow.step("Customer verified, balance confirmed", "payment 8-9, 12-13, 16")

    receipt = dash.receipt()
    assert receipt["status"] == "PENDING_CONFIRMATION"
    assert receipt["tx"] not in ("", "—") and receipt["tx"] == server_view["tx_id"]
    assert receipt["amount"] == 45_000 and receipt["replay"] == "No"
    assert dash.flow_steps()["PENDING_CONFIRMATION"] == "done"
    assert dash.flow_steps()["COMPLETED"] == "current"
    assert_charged(api.balance(key, cid), 155_000)
    flow.step("Transfer sent, receipt shown", "payment 17, 20-23")

    # -------------------------------------------------- diagram 3: confirmation
    dash.mine_block()
    dash.wait_receipt_status("COMPLETED")
    assert all(dash.flow_steps()[s] == "done" for s in PAYMENT_STEPS)
    assert api.call("GET", f"/payments/{payment_id}", key=key)[1]["status"] == "COMPLETED"
    flow.step("Block mined, payment COMPLETED", "confirmation 1-7")

    row = dash.wait_payment_listed(payment_id)
    assert (row.customer_id, row.amount, row.status) == (cid, 45_000, "COMPLETED")
    flow.step("Payment in history", "confirmation 8-10")


# ------------------------------------------------- diagram 2: the alt branches
ALT_BRANCHES = {
    # branch: (customer funds, active, expected status, expected error code, step marked failed)
    "insufficient_funds": (1_000, True, "REJECTED", "INSUFFICIENT_FUNDS", "BALANCE_CONFIRMED"),
    "inactive_customer": (100_000, False, "REJECTED", "CUSTOMER_INACTIVE", "CUSTOMER_VERIFIED"),
}


@pytest.mark.parametrize("branch", [*ALT_BRANCHES, "replay"])
def test_tc19_sequence_flow_alternative_branches(driver, base_url, api, merchant, flow, branch):
    key = merchant["api_key"]
    AuthPage(driver, base_url).open_login().log_in(merchant["email"], merchant["password"])
    dash = DashboardPage(driver, base_url).wait_loaded()

    if branch == "replay":  # alt "key already used": payment 5-6
        cid = api.create_customer(key, fund=100_000)
        idem = unique("order-replay")
        dash.pay(cid, 20_000, idempotency_key=idem)
        first_id = dash.wait_receipt_for_new_payment()
        flow.step("First request charged", "payment 1-23")

        dash.pay(cid, 20_000, idempotency_key=idem)
        dash.wait_text("receipt-replay", "Yes")
        assert dash.receipt()["payment_id"] == first_id
        assert_charged(api.balance(key, cid), 80_000)      # charged exactly once
        flow.step("Retry returns original, no 2nd charge", "payment 5-6")
        return

    funds, active, status, code, failed_step = ALT_BRANCHES[branch]
    cid = api.create_customer(key, fund=funds, active=active)
    dash.pay(cid, 50_000)
    dash.wait_receipt_for_new_payment()

    receipt = dash.receipt()
    assert receipt["status"] == status
    assert receipt["error"].startswith(code)
    assert receipt["tx"] == "—"
    steps = dash.flow_steps()
    assert steps[failed_step] == "failed"
    after = PAYMENT_STEPS[PAYMENT_STEPS.index(failed_step) + 1:]
    assert all(steps[s] == "todo" for s in after), "the flow stops at the failed step"
    assert api.balance(key, cid) == funds                  # nothing moved
    flow.step(f"{branch} rejected, nothing moved",
              "payment 10-11" if failed_step == "CUSTOMER_VERIFIED" else "payment 14-15")
