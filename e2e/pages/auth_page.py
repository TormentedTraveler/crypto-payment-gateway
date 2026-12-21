from __future__ import annotations

from e2e.pages.base_page import BasePage


class AuthPage(BasePage):
    """Sign-in and sign-up screens."""

    def open_login(self) -> "AuthPage":
        self.open("/login")
        self.visible("login-form")
        return self

    def open_signup(self) -> "AuthPage":
        self.open("/signup")
        self.visible("signup-form")
        return self

    def log_in(self, email: str, password: str) -> None:
        self.type("login-email", email)
        self.type("login-password", password)
        self.click("login-btn")

    def sign_up(self, name: str, email: str, password: str) -> None:
        self.type("signup-name", name)
        self.type("signup-email", email)
        self.type("signup-password", password)
        self.click("signup-btn")

    def login_error(self) -> str:
        return self.text("login-error")

    def signup_error(self) -> str:
        return self.text("signup-error")
