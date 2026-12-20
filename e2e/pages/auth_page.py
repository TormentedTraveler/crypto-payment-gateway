from __future__ import annotations

from e2e.pages.base_page import BasePage


class AuthPage(BasePage):
    """Signed-out screen: sign in with an API key, or register a merchant."""

    def open(self) -> "AuthPage":
        self.driver.get(self.base_url + "/")
        self.visible("auth-view")
        return self

    # ------------------------------------------------------------ sign in
    def sign_in(self, api_key: str) -> None:
        self.type("api-key", api_key)
        self.click("login-btn")

    def login_error(self) -> str:
        return self.text("login-error")

    # ----------------------------------------------------------- register
    def register(self, admin_token: str, name: str, payout_address: str = "") -> None:
        self.type("admin-token", admin_token)
        self.type("merchant-name", name)
        self.type("payout-address", payout_address)
        self.click("register-btn")

    def registered_api_key(self) -> str:
        self.visible("register-result")
        return self.value("new-api-key")

    def registered_payout_address(self) -> str:
        return self.text("new-payout-address")

    def register_error(self) -> str:
        return self.text("register-error")

    def use_new_key(self) -> None:
        self.click("use-key-btn")
