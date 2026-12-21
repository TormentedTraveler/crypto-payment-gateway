from __future__ import annotations

from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

TIMEOUT = 15


class BasePage:
    def __init__(self, driver: WebDriver, base_url: str):
        self.driver, self.base_url = driver, base_url
        # React re-renders replace elements: a node read mid-render is simply looked up again
        self.wait = WebDriverWait(driver, TIMEOUT, ignored_exceptions=(StaleElementReferenceException,))

    # ----------------------------------------------------------- primitives
    def open(self, path: str) -> None:
        self.driver.get(self.base_url + path)

    def visible(self, element_id: str) -> WebElement:
        return self.wait.until(EC.visibility_of_element_located((By.ID, element_id)))

    def gone(self, element_id: str) -> None:
        self.wait.until(EC.invisibility_of_element_located((By.ID, element_id)))

    def click(self, element_id: str) -> None:
        self.wait.until(EC.element_to_be_clickable((By.ID, element_id))).click()

    def type(self, element_id: str, text: str) -> None:
        el = self.visible(element_id)
        el.clear()
        if el.get_attribute("value"):           # React-controlled inputs can survive .clear()
            el.send_keys("\ue009a", "\ue003")   # Ctrl+A, Backspace
        el.send_keys(text)

    def text(self, element_id: str) -> str:
        return self.visible(element_id).text

    def value(self, element_id: str) -> str:
        return self.visible(element_id).get_attribute("value")

    def attr(self, element_id: str, name: str) -> str:
        return self.visible(element_id).get_attribute(name)

    def is_displayed(self, element_id: str) -> bool:
        els = self.driver.find_elements(By.ID, element_id)
        return bool(els) and els[0].is_displayed()

    def select(self, element_id: str, value: str) -> None:
        self.wait.until(lambda d: value in [o.get_attribute("value") for o in
                                            Select(d.find_element(By.ID, element_id)).options])
        Select(self.driver.find_element(By.ID, element_id)).select_by_value(value)

    def wait_text(self, element_id: str, expected: str) -> str:
        """Wait until the element's text contains `expected`; returns the full text."""
        self.wait.until(EC.text_to_be_present_in_element((By.ID, element_id), expected))
        return self.text(element_id)

    def wait_path(self, path_prefix: str) -> None:
        self.wait.until(lambda d: d.current_url.split("?")[0].removeprefix(self.base_url).startswith(path_prefix))

    def current_path(self) -> str:
        return self.driver.current_url.split("?")[0].removeprefix(self.base_url)

    def toasts(self) -> list[str]:
        return [t.text for t in self.driver.find_elements(By.CSS_SELECTOR, "#toasts .toast")]

    def wait_toast(self, contains: str) -> None:
        self.wait.until(lambda d: any(contains in t for t in self.toasts()))
