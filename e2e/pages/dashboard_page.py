"""Page objects for the signed-in dashboard (Next.js). Tables expose raw values in data-* attributes,
so the tests never parse formatted text like "45,000 sats"."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

from e2e.pages.base_page import BasePage


@dataclass
class CustomerRow:
    customer_id: str
    name: str
    status: str            # "active" | "inactive"
    balance: Optional[int]


@dataclass
class PaymentRow:
    payment_id: str
    customer_id: str
    amount: int
    status: str            # raw PaymentStatus
    reason: str            # failure code or ""


class DashboardPage(BasePage):
    # -------------------------------------------------------------- shell
    def wait_loaded(self) -> "DashboardPage":
        self.visible("app-view")
        self.visible("merchant-name")
        return self

    def merchant_name(self) -> str:
        return self.text("merchant-name")

    def logout(self) -> None:
        self.click("logout-btn")
        self.wait_path("/login")
        self.visible("login-form")

    def nav(self, section: str) -> None:
        """section: overview | payments | customers | developers"""
        self.click(f"nav-{section}")
        self.wait_path("/dashboard" if section == "overview" else f"/dashboard/{section}")

    # ---------------------------------------------------------- customers
    def add_customer(self, customer_id: str, name: str, email: str = "") -> None:
        if not self.current_path().startswith("/dashboard/customers"):
            self.nav("customers")
        self.click("add-customer-btn")
        self.visible("customer-modal")
        self.type("customer-id", customer_id)
        self.type("customer-name", name)
        if email:
            self.type("customer-email", email)
        self.click("create-customer-btn")

    def customer_error(self) -> str:
        return self.text("customer-error")

    def _row(self, customer_id: str):
        locator = (By.CSS_SELECTOR, f'#customers-table tr[data-customer-id="{customer_id}"]')
        return self.wait.until(EC.presence_of_element_located(locator))

    def customer_row(self, customer_id: str) -> CustomerRow:
        def read(_):
            r = self._row(customer_id)
            balance = r.get_attribute("data-balance")
            return CustomerRow(customer_id, r.find_element(By.CSS_SELECTOR, ".customer-name").text,
                               r.get_attribute("data-status"), int(balance) if balance else None)
        return self.wait.until(read)

    def wait_customer_balance(self, customer_id: str, balance: int) -> None:
        self.wait.until(lambda d: self.customer_row(customer_id).balance == balance)

    def wait_customer_status(self, customer_id: str, status: str) -> None:
        self.wait.until(lambda d: self.customer_row(customer_id).status == status)

    def _row_button(self, customer_id: str, css: str) -> None:
        def click(_):
            self._row(customer_id).find_element(By.CSS_SELECTOR, css).click()
            return True
        self.wait.until(click)

    def toggle_customer(self, customer_id: str) -> None:
        self._row_button(customer_id, ".toggle-active")

    def faucet_available(self, customer_id: str) -> bool:
        return bool(self._row(customer_id).find_elements(By.CSS_SELECTOR, ".fund-btn"))

    def fund(self, customer_id: str, amount: int) -> None:
        if not self.current_path().startswith("/dashboard/customers"):
            self.nav("customers")
        self._row_button(customer_id, ".fund-btn")
        self.visible("fund-modal")
        self.type("fund-amount", str(amount))
        self.click("fund-submit")
        self.gone("fund-modal")

    # ------------------------------------------------------------ payment
    def open_new_payment(self) -> None:
        self.click("header-new-payment")
        self.wait_path("/dashboard/payments/new")
        self.visible("pay-btn")

    def pay(self, customer_id: str, amount, description: str = "", idempotency_key: str | None = None) -> None:
        self.open_new_payment()
        self.select("pay-customer", customer_id)
        self.type("pay-amount", str(amount))
        if description:
            self.type("pay-description", description)
        if idempotency_key is not None:
            self.click("advanced-toggle")
            self.type("pay-idem", idempotency_key)
        self.click("pay-btn")

    def idempotency_key(self) -> str:
        if not self.is_displayed("pay-idem"):
            self.click("advanced-toggle")
        self.wait.until(lambda d: self.value("pay-idem"))
        return self.value("pay-idem")

    def pay_error(self) -> str:
        return self.text("pay-error")

    def wait_receipt_for_new_payment(self, previous_id: str = "") -> str:
        """Wait for the receipt page of a payment other than `previous_id`; returns its id."""
        self.wait.until(lambda d: "/dashboard/payments/" in d.current_url and "/new" not in d.current_url)
        self.visible("receipt")
        self.wait.until(lambda d: d.find_element(By.ID, "receipt-id").text not in ("", previous_id))
        return self.text("receipt-id")

    def receipt(self) -> dict:
        self.visible("receipt")
        return {
            "payment_id": self.text("receipt-id"),
            "status": self.attr("receipt-status", "data-status"),
            "customer": self.text("receipt-customer"),
            "amount": int(self.attr("receipt-amount", "data-amount")),
            "tx": self.text("receipt-tx").strip(),
            "replay": self.text("receipt-replay"),
            "error": self.text("receipt-error") if self.is_displayed("receipt-error") else "",
        }

    def wait_receipt_status(self, status: str) -> None:
        self.wait.until(lambda d: d.find_element(By.ID, "receipt-status").get_attribute("data-status") == status)

    def flow_steps(self) -> dict:
        """{step: 'done' | 'failed' | 'current' | 'todo'} as drawn in the timeline."""
        return {li.get_attribute("data-step"): li.get_attribute("data-state")
                for li in self.driver.find_elements(By.CSS_SELECTOR, "#flow-steps li")}

    def mine_block(self) -> None:
        self.click("mine-btn")

    # ----------------------------------------------------------- payments
    def payments(self) -> List[PaymentRow]:
        if not self.current_path() == "/dashboard/payments":
            self.nav("payments")
        panel = self.visible("payments-panel")
        self.wait.until(lambda d: panel.get_attribute("data-loading") == "false")
        before = panel.get_attribute("data-loads")
        self.click("refresh-payments-btn")
        self.wait.until(lambda d: panel.get_attribute("data-loads") != before
                        and panel.get_attribute("data-loading") == "false")

        def read(_):
            rows = [PaymentRow(r.get_attribute("data-payment-id"), r.get_attribute("data-customer"),
                               int(r.get_attribute("data-amount")), r.get_attribute("data-status"),
                               r.get_attribute("data-reason"))
                    for r in self.driver.find_elements(By.CSS_SELECTOR, "#payments-table tbody tr")]
            return rows or [None]
        return [r for r in self.wait.until(read) if r is not None]

    def wait_payment_listed(self, payment_id: str) -> PaymentRow:
        return next(p for p in self.payments() if p.payment_id == payment_id)

    # --------------------------------------------------------- developers
    def rotate_api_key(self) -> str:
        self.nav("developers")
        self.click("rotate-key-btn")
        self.click("rotate-confirm")
        self.visible("api-key-result")
        return self.value("new-api-key")
