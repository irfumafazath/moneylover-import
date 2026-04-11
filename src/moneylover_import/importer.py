from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as ec
from selenium.webdriver.support.ui import WebDriverWait

from moneylover_import.schema import ValidationError, parse_transaction, validate_required_columns
from moneylover_import.selectors import (
    SELECTORS,
    category_option,
    category_tab,
    day_option,
    month_option,
    wallet_option,
    year_option,
)

load_dotenv()

TABS = {"Expense": 2, "Income": 3}


class ImporterError(RuntimeError):
    """Raised when browser automation cannot continue safely."""


def init_driver() -> WebDriver:
    chrome_options = webdriver.ChromeOptions()
    chrome_options.add_experimental_option("detach", True)

    user_data_dir = os.environ.get("CHROME_USER_DATA_DIR")
    if user_data_dir:
        chrome_options.add_argument(f"user-data-dir={user_data_dir}")

    if os.environ.get("ENV") == "docker":
        driver = webdriver.Remote("http://chrome:4444/wd/hub", options=chrome_options)
    else:
        driver = webdriver.Chrome(options=chrome_options)

    driver.get("https://web.moneylover.me/")
    return driver


def wait_for_xpath(driver: WebDriver, xpath: str, timeout: int = 20):
    return WebDriverWait(driver, timeout).until(ec.presence_of_element_located((By.XPATH, xpath)))


def click_when_clickable(driver: WebDriver, xpath: str, *, scroll_into_view: bool = False):
    last_exc: Exception | None = None
    for _ in range(3):
        try:
            element = WebDriverWait(driver, 20).until(
                ec.element_to_be_clickable((By.XPATH, xpath))
            )
            if scroll_into_view:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
            element.click()
            return
        except (StaleElementReferenceException, TimeoutException) as exc:
            last_exc = exc
            time.sleep(0.4)

    raise ImporterError(f"Unable to click element: {xpath}") from last_exc


def enter_text(driver: WebDriver, xpath: str, text: str):
    element = wait_for_xpath(driver, xpath)
    element.clear()
    element.send_keys(text)


def login(driver: WebDriver):
    username = os.environ.get("MONEYLOVER_USER_NAME")
    password = os.environ.get("MONEYLOVER_PASSWORD")
    if not username or not password:
        raise ImporterError("MONEYLOVER_USER_NAME and MONEYLOVER_PASSWORD must be set")

    enter_text(driver, SELECTORS["login_email"], username)
    enter_text(driver, SELECTORS["login_password"], password)
    click_when_clickable(driver, SELECTORS["login_button"])


def read_workbook(path: Path) -> dict[str, pd.DataFrame]:
    if not path.exists():
        raise FileNotFoundError(
            f"Workbook not found: {path}. Create it from the README template."
        )

    workbook = pd.read_excel(path, sheet_name=None)
    if not workbook:
        raise ValidationError("Workbook has no sheets")

    for sheet, df in workbook.items():
        validate_required_columns(df, sheet)

    return workbook


def run_import(path: Path):
    workbook = read_workbook(path)
    driver = init_driver()

    try:
        print("Logging in...")
        login(driver)
        print("Login success")

        for wallet, df in workbook.items():
            for idx, row in df.iterrows():
                tx = parse_transaction(row)
                tab_id = TABS[tx.title]
                print(f"{wallet}-{idx}")

                click_when_clickable(driver, SELECTORS["add_transaction"])
                click_when_clickable(driver, SELECTORS["wallet_dropdown"])
                click_when_clickable(driver, wallet_option(wallet), scroll_into_view=True)

                click_when_clickable(driver, SELECTORS["category_dropdown"])
                click_when_clickable(driver, category_tab(tx.title))
                click_when_clickable(
                    driver,
                    category_option(tab_id, tx.category),
                    scroll_into_view=True,
                )

                click_when_clickable(driver, SELECTORS["date_dropdown"])
                click_when_clickable(driver, SELECTORS["date_year_toggle"])
                click_when_clickable(driver, year_option(tx.date.year), scroll_into_view=True)
                click_when_clickable(
                    driver,
                    month_option(tx.date.strftime("%b")),
                    scroll_into_view=True,
                )
                click_when_clickable(driver, day_option(tx.date.day), scroll_into_view=True)

                enter_text(driver, SELECTORS["amount_input"], tx.amount)
                enter_text(driver, SELECTORS["note_input"], tx.note)
                click_when_clickable(driver, SELECTORS["save_button"])
                time.sleep(1)
    finally:
        if os.environ.get("KEEP_BROWSER_OPEN", "0") != "1":
            driver.quit()
