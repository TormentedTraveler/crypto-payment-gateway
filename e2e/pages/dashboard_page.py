from __future__ import annotations

from dataclasses import dataclass
from typing import List

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

from e2e.pages.base_page import BasePage


@dataclass
class CustomerRow:
    customer_id: str
    name: str
    status: str
    balance: str


@dataclass
class PaymentRow:
    payment_id: str
    customer_id: str
    amount: str
    status: str
    reason: str


class DashboardPage(BasePage):
    """Signed-in merchant dashboard: Customers, New payment and Payments tabs."""

    def wait_loaded(self) -> "DashboardPage":
        self.visible("app-view")
        return self

    def merchant_name(self) -> str:
        return self.text("merchant-name-label")

    def logout(self) -> None:
        self.click("logout-btn")
        self.visible("auth-view")

    def go(self, tab: str) -> None:
        self.click(f"tab-{tab}")
        self.visible(f"panel-{tab}")

    # ----------------------------------------------------------- customers
    def add_customer(self, customer_id: str, name: str, email: str = "") -> None:
        self.go("customers")
        self.type("customer-id", customer_id)
        self.type("customer-name", name)
        self.type("customer-email", email)
        self.click("create-customer-btn")

    def customer_error(self) -> str:
        return self.text("customer-error")

    def _row(self, customer_id: str):
        locator = (By.CSS_SELECTOR, f'#customers-table tr[data-customer-id="{customer_id}"]')
        return self.wait.until(EC.presence_of_element_located(locator))

    def customer_row(self, customer_id: str) -> CustomerRow:
        def read(_):
            cells = [c.text for c in self._row(customer_id).find_elements(By.TAG_NAME, "td")]
            return CustomerRow(cells[0], cells[1], cells[3], cells[4])
        return self.wait.until(read)

    def wait_customer_balance(self, customer_id: str, balance: int) -> None:
        self.wait.until(lambda d: self.customer_row(customer_id).balance == str(balance))

    def wait_customer_status(self, customer_id: str, status: str) -> None:
        self.wait.until(lambda d: self.customer_row(customer_id).status == status)

    def toggle_customer(self, customer_id: str) -> None:
        def click(_):
            self._row(customer_id).find_element(By.CSS_SELECTOR, ".toggle-active").click()
            return True
        self.wait.until(click)

    def faucet_available(self) -> bool:
        return self.is_displayed("fund-form")

    def fund(self, customer_id: str, amount: int) -> None:
        self.go("customers")
        self.select("fund-customer", customer_id)
        self.type("fund-amount", str(amount))
        self.click("fund-btn")

    # ------------------------------------------------------------- payment
    def pay(self, customer_id: str, amount, description: str = "", idempotency_key: str | None = None) -> None:
        self.go("pay")
        self.select("pay-customer", customer_id)
        self.type("pay-amount", str(amount))
        self.type("pay-description", description)
        if idempotency_key is not None:
            self.type("pay-idem", idempotency_key)
        self.click("pay-btn")

    def idempotency_key(self) -> str:
        return self.value("pay-idem")

    def pay_error(self) -> str:
        return self.text("pay-error")

    def wait_receipt_for_new_payment(self, previous_id: str = "") -> str:
        """Wait until the receipt shows a payment other than `previous_id`; returns its id."""
        self.visible("receipt")
        self.wait.until(lambda d: d.find_element(By.ID, "receipt-id").text not in ("", previous_id))
        return self.text("receipt-id")

    def receipt(self) -> dict:
        self.visible("receipt")
        return {
            "payment_id": self.text("receipt-id"),
            "status": self.text("receipt-status"),
            "customer": self.text("receipt-customer"),
            "amount": self.text("receipt-amount"),
            "tx": self.text("receipt-tx"),
            "replay": self.text("receipt-replay"),
            "error": self.text("receipt-error") if self.is_displayed("receipt-error") else "",
        }

    def wait_receipt_status(self, status: str) -> None:
        self.wait_text("receipt-status", status)

    def flow_steps(self) -> dict:
        """{step: 'done' | 'failed' | 'todo'} as drawn in the receipt."""
        out = {}
        for li in self.driver.find_elements(By.CSS_SELECTOR, "#flow-steps li"):
            cls = li.get_attribute("class") or ""
            out[li.get_attribute("data-step")] = "failed" if "failed" in cls else "done" if "done" in cls else "todo"
        return out

    def mine_block(self) -> None:
        self.click("mine-btn")

    def refresh_payment(self) -> None:
        self.click("refresh-payment-btn")

    # ------------------------------------------------------------ payments
    def payments(self) -> List[PaymentRow]:
        self.go("payments")
        table = self.driver.find_element(By.ID, "payments-table")
        before = table.get_attribute("data-loads")
        self.click("refresh-payments-btn")
        self.wait.until(lambda d: table.get_attribute("data-loads") != before)

        def read(_):  # re-read from scratch if a render replaces rows mid-read (stale is ignored)
            rows = []
            for r in self.driver.find_elements(By.CSS_SELECTOR, "#payments-table tbody tr"):
                c = [td.text for td in r.find_elements(By.TAG_NAME, "td")]
                rows.append(PaymentRow(c[1], c[2], c[3], c[4], c[5]))
            return rows or [None]
        rows = self.wait.until(read)
        return [r for r in rows if r is not None]

    def wait_payment_listed(self, payment_id: str) -> PaymentRow:
        return next(p for p in self.payments() if p.payment_id == payment_id)
