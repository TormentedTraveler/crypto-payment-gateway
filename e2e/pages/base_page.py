from __future__ import annotations

from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

TIMEOUT = 10


class BasePage:
    def __init__(self, driver: WebDriver, base_url: str):
        self.driver, self.base_url = driver, base_url
        # tables are re-rendered after every change: a row read mid-render is simply re-read
        self.wait = WebDriverWait(driver, TIMEOUT, ignored_exceptions=(StaleElementReferenceException,))

    # ----------------------------------------------------------- primitives
    def visible(self, element_id: str) -> WebElement:
        return self.wait.until(EC.visibility_of_element_located((By.ID, element_id)))

    def gone(self, element_id: str) -> None:
        self.wait.until(EC.invisibility_of_element_located((By.ID, element_id)))

    def click(self, element_id: str) -> None:
        self.wait.until(EC.element_to_be_clickable((By.ID, element_id))).click()

    def type(self, element_id: str, text: str) -> None:
        el = self.visible(element_id)
        el.clear()
        el.send_keys(text)

    def text(self, element_id: str) -> str:
        return self.visible(element_id).text

    def value(self, element_id: str) -> str:
        return self.visible(element_id).get_attribute("value")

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

    def flash(self) -> str:
        return self.text("flash")
