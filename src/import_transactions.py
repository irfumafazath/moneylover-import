"""
Bulk-import transactions into the Money Lover web app (https://web.moneylover.me/)
from a MoneyLover-format CSV, driving the UI with Selenium.

Rewritten for modern Chrome + Selenium (was pinned to Chrome 98 / old Selenium API).

CSV columns expected (MoneyLover export format):
    ID, Note, Amount, Category, Account, Currency, Date, Event, Exclude Report

Rules:
  * Amount < 0  -> Expense tab, |Amount| entered.  Amount > 0 -> Income tab.
  * Account                  -> wallet (exact match; sets the currency).
  * "Incoming transfer" / "Outgoing transfer" categories are SKIPPED (the UI
    cannot create true transfers) and written to output/skipped_transfers.csv.
  * "Uncategorized"          -> "Other Expense" (neg) / "Other Income" (pos).
  * Date dd/mm/yyyy          -> date picker (year / month / day).

Usage (from the repo root, with the venv python):
    python src/import_transactions.py --dry-run           # parse + summarise, no browser
    python src/import_transactions.py --inspect login     # dump login DOM to output/
    python src/import_transactions.py --inspect dialog    # dump add-transaction DOM
    python src/import_transactions.py --scan              # report missing wallets/categories
    python src/import_transactions.py --limit 1           # import first eligible row (test)
    python src/import_transactions.py                     # import everything eligible (resumable)
    python src/import_transactions.py --retry-failed      # re-import rows from output/failed.csv
"""

import argparse
import csv
import os
import sys
import time
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import TimeoutException
from dotenv import load_dotenv

load_dotenv()

# ============================ PATHS / CONFIG ============================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(SCRIPT_DIR)                 # .../bulk/moneylover-import
PARENT_DIR = os.path.dirname(REPO_DIR)                 # .../bulk
DEFAULT_CSV = os.path.join(PARENT_DIR, "MoneyLover-NEW-Imports-2026-05-22.csv")
OUTPUT_DIR = os.path.join(REPO_DIR, "output")

WAIT = 25          # default explicit-wait seconds
SHORT_WAIT = 6     # quick presence checks

TRANSFER_CATEGORIES = {"incoming transfer", "outgoing transfer",
                       "transfer in", "transfer out"}

# Explicit category remaps (applied before the in-tab availability check).
CATEGORY_REMAP = {"Family": "Friends & Family"}

# ============================ SELECTORS ================================
# Centralised so they are easy to repair against the live DOM.
# (Confirmed/updated via --inspect against the current Money Lover web app.)

SEL = {
    # login page
    "login_email": [
        "//input[@type='email']",
        "//input[@placeholder='Email']",
        "//input[contains(@placeholder,'mail') or contains(@placeholder,'Mail')]",
    ],
    "login_password": ["//input[@type='password']", "//input[@placeholder='Password']"],
    "login_submit": [
        "//button[normalize-space(.)='LOGIN']",
        "//button[contains(translate(., 'abcdefghijklmnopqrstuvwxyz', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'LOGIN') "
        "and not(contains(., 'Apple')) and not(contains(., 'Google'))]",
    ],
    # logged-in indicator / add-transaction trigger
    "add_transaction": [
        "//button[.//*[contains(text(), 'Add transaction')]]",
        "//button[contains(translate(., 'abcdefghijklmnopqrstuvwxyz', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'ADD TRANSACTION')]",
        "//*[contains(@class,'add-transaction')]",
    ],
    # add-transaction dialog field "triggers" (the clickable rows in the dialog)
    "wallet_trigger": '(//*[@title="Wallet"]/div[contains(@class, "search-border")])[2]',
    "category_trigger": '(//*[@title="Category"]/div[contains(@class, "search-border")])[2]',
    "date_trigger": '(//*[@title="Date"]/div[contains(@class, "search-border")])[2]',
    # wallet picker: each item is div.focus-wallet containing div.name-wallet (exact name)
    "wallet_item": ('//div[contains(@class, "focus-wallet")]'
                    '[.//div[contains(@class, "name-wallet") and normalize-space(text())="{wallet}"]]'),
    "wallet_name_list": '//div[contains(@class, "focus-wallet")]//div[contains(@class, "name-wallet")]',
    # category picker: tab anchors are #tab-2 (Expense) / #tab-3 (Income); items carry div.category-name
    "category_tab_link": '//a[@href="#tab-{tab_id}"]',
    "category_search": '//input[@id="input-search-focus"]',
    "category_item": ('//div[(contains(@class, "category-item") or contains(@class, "child-category-item")) '
                      'and .//div[contains(@class, "category-name") and normalize-space(text())="{category}"]]'),
    "category_name_visible": '//div[contains(@class, "category-name")]',
    # date picker (Vuetify drill-down: year -> month -> day)
    "date_year_title": '//div[contains(@class, "picker-date")]//div[contains(@class, "v-date-picker-title__year")]',
    "date_year_item": '//ul[contains(@class, "v-date-picker-years")]//li[normalize-space(text())="{year}"]',
    "date_month_item": '//div[contains(@class, "v-date-picker-table--month")]//button[.//div[normalize-space(text())="{month}"]]',
    "date_day_item": '//div[contains(@class, "v-date-picker-table--date")]//button[.//div[normalize-space(text())="{day}"]]',
    # amount / note / save
    "amount_input": '//div[contains(@class, "v-dialog--active")]//input[@min="0" and @maxlength="23"]',
    "note_input": '//div[contains(@class, "v-dialog--active")]//input[@id="note"]',
    "save_button": ('//div[contains(@class, "v-dialog--active")]//div[contains(@class, "transaction-action")]'
                    '//button[contains(@class, "done") and not(@disabled) and not(contains(@class, "v-btn--disabled"))]'),
    "active_dialog": '//div[contains(@class, "v-dialog--active")]',
}

TAB_IDS = {"Expense": 2, "Income": 3}

# ============================ SELENIUM HELPERS =========================


def wait_present(driver, xpath, timeout=WAIT):
    return WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((By.XPATH, xpath)))


def find_first(driver, xpaths, timeout=WAIT):
    """Return the first element matching any xpath in the list, else raise."""
    end = time.time() + timeout
    last_err = None
    while time.time() < end:
        for xp in xpaths:
            els = driver.find_elements(By.XPATH, xp)
            for el in els:
                if el.is_displayed():
                    return el
        time.sleep(0.25)
    raise TimeoutException("None of the selectors matched: %s" % xpaths)


def click_xpath(driver, xpath, timeout=WAIT, scroll=False):
    el = wait_present(driver, xpath, timeout)
    if scroll:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    try:
        WebDriverWait(driver, timeout).until(EC.element_to_be_clickable(el)).click()
    except Exception:
        try:
            el.click()
        except Exception:
            driver.execute_script("arguments[0].click();", el)
    return el


def type_into(driver, xpath, text, timeout=WAIT, clear=True):
    el = wait_present(driver, xpath, timeout)
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    try:
        WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((By.XPATH, xpath)))
    except Exception:
        pass
    try:
        el.click()
    except Exception:
        try:
            driver.execute_script("arguments[0].focus();", el)
        except Exception:
            pass
    if clear:
        el.send_keys(Keys.CONTROL, "a")
        el.send_keys(Keys.DELETE)
    el.send_keys(str(text))
    return el


def click_visible(driver, xpath, timeout=WAIT, scroll=True):
    """Click the first *displayed* element matching xpath (scoped naturally to the
    visible tab/pane). Scrolls into view and falls back to a JS click."""
    end = time.time() + timeout
    while time.time() < end:
        for el in driver.find_elements(By.XPATH, xpath):
            try:
                if not el.is_displayed():
                    continue
            except Exception:
                continue
            if scroll:
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            try:
                el.click()
            except Exception:
                driver.execute_script("arguments[0].click();", el)
            return el
        time.sleep(0.3)
    raise TimeoutException("No visible element for %s" % xpath)


def wait_gone(driver, xpath, timeout=WAIT):
    WebDriverWait(driver, timeout).until_not(
        EC.presence_of_element_located((By.XPATH, xpath)))


def wait_invisible(driver, xpath, timeout=WAIT):
    """Wait until no element matching xpath is displayed (i.e. an overlay/picker closed)."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            if not any(e.is_displayed() for e in driver.find_elements(By.XPATH, xpath)):
                return True
        except Exception:
            return True
        time.sleep(0.25)
    return False


# ============================ DRIVER / LOGIN ===========================


def init_driver():
    chrome_options = webdriver.ChromeOptions()
    chrome_options.add_experimental_option("detach", True)
    user_data_dir = os.environ.get("CHROME_USER_DATA_DIR") or os.path.join(REPO_DIR, "chrome-data")
    chrome_options.add_argument("user-data-dir=" + user_data_dir)
    # Quiet down noisy logging and the automation banner.
    chrome_options.add_experimental_option("excludeSwitches", ["enable-logging", "enable-automation"])
    if os.environ.get("ENV") == "docker":
        driver = webdriver.Remote(
            command_executor="http://chrome:4444/wd/hub",
            options=chrome_options,
        )
    else:
        driver = webdriver.Chrome(options=chrome_options)
    driver.set_window_size(1280, 1000)
    driver.get("https://web.moneylover.me/")
    return driver


def is_logged_in(driver, timeout=SHORT_WAIT):
    try:
        find_first(driver, SEL["add_transaction"], timeout)
        return True
    except TimeoutException:
        return False


def login_form_present(driver):
    return any(e.is_displayed() for e in driver.find_elements(By.XPATH, "//input[@type='password']"))


def device_limit_present(driver):
    for e in driver.find_elements(By.XPATH, "//*[contains(@class,'list-devices')]"):
        if e.is_displayed():
            return True
    for e in driver.find_elements(By.XPATH, "//*[contains(@class,'title-dialog')]"):
        if e.is_displayed() and "Device limit" in e.text:
            return True
    return False


def _shot(driver, name):
    try:
        driver.save_screenshot(os.path.join(OUTPUT_DIR, name))
    except Exception:
        pass


def handle_device_limit(driver):
    """If the 'Device limit exceeded' gate is shown, remove one old (non-current) Web
    Browser session and click Continue to enter the app. Returns True if handled."""
    # Give the gate a moment to render after auth.
    end = time.time() + 10
    while time.time() < end and not device_limit_present(driver):
        time.sleep(1)
    if not device_limit_present(driver):
        return False

    print("Device-limit gate detected; removing one old 'Web Browser' session...")
    _shot(driver, "device_1_gate.png")

    # A removable Web device: a wrap-item that is NOT the active device and whose
    # platform icon title is 'Web'.
    web_item_xp = ("//div[contains(@class,'list-devices')]//div[contains(@class,'wrap-item') "
                   "and not(contains(@class,'device-actived')) "
                   "and .//*[local-name()='title' and normalize-space(text())='Web']]")
    items = [e for e in driver.find_elements(By.XPATH, web_item_xp) if e.is_displayed()]
    if not items:
        raise RuntimeError("No removable 'Web Browser' device found in the device-limit dialog.")
    remove_btn = items[0].find_element(By.XPATH, ".//div[contains(@class,'remove-device')]")
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", remove_btn)
    driver.execute_script("arguments[0].click();", remove_btn)
    time.sleep(1.5)
    _shot(driver, "device_2_after_remove_click.png")

    # A confirmation dialog may appear -> click its Continue / OK / Yes.
    confirm_xpaths = [
        "//button[contains(@class,'dialog-confirm-action-btn')][.//*[normalize-space(text())='Continue']]",
        "//button[.//*[normalize-space(text())='Continue']]",
        "//button[.//*[normalize-space(text())='OK']]",
        "//button[.//*[normalize-space(text())='Yes']]",
    ]
    for cxp in confirm_xpaths:
        els = [e for e in driver.find_elements(By.XPATH, cxp) if e.is_displayed() and e.is_enabled()]
        if els:
            driver.execute_script("arguments[0].click();", els[0])
            print("   confirmed removal")
            break
    time.sleep(2.5)
    _shot(driver, "device_3_after_confirm.png")

    # Click the (now-enabled) Continue on the device-limit dialog to enter the app.
    cont_xp = ("//button[not(contains(@class,'v-btn--disabled')) and not(@disabled) "
               "and .//*[normalize-space(text())='Continue']]")
    end = time.time() + 25
    clicked = False
    while time.time() < end:
        els = [e for e in driver.find_elements(By.XPATH, cont_xp) if e.is_displayed()]
        if els:
            driver.execute_script("arguments[0].click();", els[0])
            clicked = True
            break
        time.sleep(1)
    time.sleep(3)
    _shot(driver, "device_4_after_continue.png")
    if not clicked:
        print("   WARNING: could not click the enabled Continue button automatically.")
    return True


def login(driver):
    """Idempotent login. Reuses the persisted session; auto-fills credentials if a
    login form is shown; success = the login form disappears (covers 2FA up to 180s).
    Also clears the 'Device limit exceeded' gate if shown."""
    # Let the SPA render either the login form or the app shell.
    end = time.time() + 25
    while time.time() < end:
        if login_form_present(driver) or is_logged_in(driver, 2) or device_limit_present(driver):
            break
        time.sleep(1)

    if login_form_present(driver):
        email_el = find_first(driver, SEL["login_email"], timeout=SHORT_WAIT)
        email_el.clear()
        email_el.send_keys(os.environ.get("MONEYLOVER_USER_NAME", ""))
        pwd_el = find_first(driver, SEL["login_password"], timeout=SHORT_WAIT)
        pwd_el.clear()
        pwd_el.send_keys(os.environ.get("MONEYLOVER_PASSWORD", ""))
        try:
            find_first(driver, SEL["login_submit"], timeout=4).click()
        except TimeoutException:
            pwd_el.send_keys(Keys.RETURN)
        print("Submitted login form; waiting for the app to load...")
        end = time.time() + 180
        while time.time() < end:
            if not login_form_present(driver):
                break
            time.sleep(2)
        else:
            raise RuntimeError("Could not confirm login within 180s. "
                               "If 2FA/captcha is shown, complete it in the browser and rerun.")
        time.sleep(3)
    else:
        print("Already logged in (persisted session).")
        time.sleep(2)

    handle_device_limit(driver)
    print("Login flow complete.")


# ============================ CSV / NORMALISATION ======================


def parse_date(cell):
    cell = str(cell).strip()
    if isinstance(cell, datetime):
        d = cell
    else:
        try:
            d = datetime.strptime(cell, "%d/%m/%Y")
        except ValueError:
            d = datetime.strptime(cell, "%d-%b-%Y")
    return d.year, d.strftime("%b"), d.day


def format_amount(value):
    """abs amount, no trailing zeros: 1.0->'1', 76.55->'76.55', 1500.0->'1500'."""
    s = "{:.2f}".format(abs(value)).rstrip("0").rstrip(".")
    return s or "0"


def load_rows(csv_path):
    """Read the CSV and split into (importable, skipped_transfers)."""
    importable, transfers = [], []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            cat = (raw.get("Category") or "").strip()
            try:
                amt = float(str(raw.get("Amount", "")).replace(",", ""))
            except ValueError:
                continue
            if cat.lower() in TRANSFER_CATEGORIES:
                transfers.append(raw)
                continue
            tab = "Income" if amt > 0 else "Expense"
            cat = CATEGORY_REMAP.get(cat, cat)
            if cat.lower() == "uncategorized" or cat == "":
                cat = "Other Income" if amt > 0 else "Other Expense"
            year, month, day = parse_date(raw["Date"])
            importable.append({
                "id": (raw.get("ID") or "").strip(),
                "wallet": (raw.get("Account") or "").strip(),
                "tab": tab,
                "category": cat,
                "amount": format_amount(amt),
                "note": (raw.get("Note") or "").strip(),
                "year": year, "month": month, "day": day,
                "raw": raw,
            })
    return importable, transfers


def ensure_output_dir():
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def load_done_ids():
    path = os.path.join(OUTPUT_DIR, "done.log")
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        return set(line.strip() for line in f if line.strip())


def mark_done(tx_id):
    with open(os.path.join(OUTPUT_DIR, "done.log"), "a", encoding="utf-8") as f:
        f.write(tx_id + "\n")


def log_failure(tx, reason):
    path = os.path.join(OUTPUT_DIR, "failed.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["id", "wallet", "tab", "category", "amount", "date", "note", "reason"])
        w.writerow([tx["id"], tx["wallet"], tx["tab"], tx["category"], tx["amount"],
                    "%02d/%s/%d" % (tx["day"], tx["month"], tx["year"]), tx["note"], reason])


def finalize_categories(importable, avail_cats):
    """Replace any category not available in the row's tab with Other Income/Other Expense.
    Returns the number of rows changed."""
    changed = 0
    for t in importable:
        avail = avail_cats.get(t["tab"], set())
        if t["category"] not in avail:
            t["category"] = "Other Income" if t["tab"] == "Income" else "Other Expense"
            changed += 1
    return changed


def load_failed_rows():
    """Read output/failed.csv and return normalised row dicts ready for import.
    Date format in failed.csv is 'DD/Mon/YYYY' (e.g. '13/May/2026')."""
    path = os.path.join(OUTPUT_DIR, "failed.csv")
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            try:
                d = datetime.strptime(raw["date"].strip(), "%d/%b/%Y")
            except ValueError:
                d = datetime.strptime(raw["date"].strip(), "%d/%m/%Y")
            rows.append({
                "id": raw["id"].strip(),
                "wallet": raw["wallet"].strip(),
                "tab": raw["tab"].strip(),
                "category": raw["category"].strip(),
                "amount": raw["amount"].strip(),
                "note": raw["note"].strip(),
                "year": d.year,
                "month": d.strftime("%b"),
                "day": d.day,
            })
    return rows


def write_skipped_transfers(transfers):
    if not transfers:
        return
    path = os.path.join(OUTPUT_DIR, "skipped_transfers.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(transfers[0].keys()))
        w.writeheader()
        w.writerows(transfers)
    print("Wrote %d skipped transfer rows -> %s" % (len(transfers), path))


# ============================ IMPORT ONE TX ============================


def select_wallet(driver, wallet):
    click_xpath(driver, SEL["wallet_trigger"])
    time.sleep(0.5)
    click_visible(driver, SEL["wallet_item"].format(wallet=wallet))
    # Wait for the wallet menu to close before touching the next field.
    wait_invisible(driver, SEL["wallet_name_list"], 10)
    time.sleep(0.3)


def select_category(driver, tab, category):
    click_xpath(driver, SEL["category_trigger"])
    click_xpath(driver, SEL["category_tab_link"].format(tab_id=TAB_IDS[tab]))
    time.sleep(0.6)
    # Filter via the search box (robust for long custom lists), then click the exact match.
    search_els = [e for e in driver.find_elements(By.XPATH, SEL["category_search"]) if e.is_displayed()]
    if search_els:
        try:
            search_els[0].send_keys(Keys.CONTROL, "a")
            search_els[0].send_keys(Keys.DELETE)
            search_els[0].send_keys(category)
            time.sleep(0.8)
        except Exception:
            pass
    click_visible(driver, SEL["category_item"].format(category=category))
    # Wait for the category dropdown to close.
    wait_invisible(driver, SEL["category_search"], 10)
    time.sleep(0.3)


def select_date(driver, year, month, day):
    click_xpath(driver, SEL["date_trigger"])
    time.sleep(0.6)
    click_xpath(driver, SEL["date_year_title"])
    time.sleep(0.8)
    click_visible(driver, SEL["date_year_item"].format(year=year))
    time.sleep(0.8)
    click_visible(driver, SEL["date_month_item"].format(month=month))
    time.sleep(0.8)
    click_visible(driver, SEL["date_day_item"].format(day=day))
    # Wait for the date picker overlay to fully close (prevents intercepting the amount click).
    wait_invisible(driver, '//div[contains(@class, "picker-date")]', 10)
    time.sleep(0.4)


def dialog_is_open(driver):
    return any(e.is_displayed() for e in driver.find_elements(By.XPATH, SEL["active_dialog"]))


def open_add_dialog(driver):
    """Open the Add-transaction dialog, retrying the click until the dialog appears.
    Right after a save the app re-renders the list, so the first click can be a no-op.
    After 2 failed attempts, auto-dismisses the device-limit gate if it reappeared mid-run
    (e.g. because the user opened MoneyLover on another device)."""
    for attempt in range(5):
        # After 2 failed click attempts, check for the device-limit gate and clear it.
        if attempt == 2:
            if handle_device_limit(driver):
                print("   device-limit gate cleared mid-run; continuing...")
        try:
            click_xpath(driver, find_first_xpath(driver, SEL["add_transaction"], timeout=10))
        except TimeoutException:
            time.sleep(0.5)
            continue
        end = time.time() + 6
        while time.time() < end:
            if dialog_is_open(driver):
                time.sleep(0.5)
                return
            time.sleep(0.25)
    raise TimeoutException("Add-transaction dialog did not open")


def import_transaction(driver, tx, shots=False):
    open_add_dialog(driver)
    select_wallet(driver, tx["wallet"])
    select_category(driver, tx["tab"], tx["category"])
    select_date(driver, tx["year"], tx["month"], tx["day"])
    type_into(driver, SEL["amount_input"], tx["amount"])
    if tx["note"]:
        type_into(driver, SEL["note_input"], tx["note"])
    time.sleep(0.4)
    if shots:
        _shot(driver, "row_%s_filled.png" % tx["id"])
    # Save (button enables once wallet + category + amount are valid).
    click_xpath(driver, SEL["save_button"])
    # Wait for the dialog to close before moving on.
    try:
        wait_gone(driver, SEL["active_dialog"], timeout=15)
    except TimeoutException:
        time.sleep(3)


def find_first_xpath(driver, xpaths, timeout=WAIT):
    """Return the xpath string of the first matching/displayed element."""
    end = time.time() + timeout
    while time.time() < end:
        for xp in xpaths:
            for el in driver.find_elements(By.XPATH, xp):
                if el.is_displayed():
                    return xp
        time.sleep(0.25)
    raise TimeoutException("None matched: %s" % xpaths)


# ============================ SCAN / INSPECT ===========================


def read_ui_wallets(driver):
    click_xpath(driver, find_first_xpath(driver, SEL["add_transaction"]))
    wait_present(driver, SEL["active_dialog"], 10)
    click_xpath(driver, SEL["wallet_trigger"])
    time.sleep(1.2)
    names = []
    for el in driver.find_elements(By.XPATH, SEL["wallet_name_list"]):
        t = el.text.strip()
        if t:
            names.append(t)
    driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
    time.sleep(0.6)
    driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
    time.sleep(0.6)
    return names


def read_ui_categories(driver):
    click_xpath(driver, find_first_xpath(driver, SEL["add_transaction"]))
    wait_present(driver, SEL["active_dialog"], 10)
    click_xpath(driver, SEL["category_trigger"])
    result = {}
    for tab, tab_id in TAB_IDS.items():
        click_xpath(driver, SEL["category_tab_link"].format(tab_id=tab_id))
        time.sleep(1.2)
        cats = set()
        for el in driver.find_elements(By.XPATH, SEL["category_name_visible"]):
            try:
                if el.is_displayed() and el.text.strip():
                    cats.add(el.text.strip())
            except Exception:
                pass
        result[tab] = sorted(cats)
    driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
    time.sleep(0.6)
    driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
    time.sleep(0.6)
    return result


def run_scan(driver, importable):
    print("\n=== PRE-FLIGHT SCAN ===")
    ui_wallets = read_ui_wallets(driver)
    print("Wallets found in account (%d): %s" % (len(ui_wallets), ui_wallets))
    need_wallets = sorted(set(t["wallet"] for t in importable))
    missing_w = [w for w in need_wallets if w not in ui_wallets]
    print("CSV wallets (%d): %s" % (len(need_wallets), need_wallets))
    print("MISSING wallets: %s" % (missing_w or "none"))

    ui_cats = read_ui_categories(driver)
    for tab in ("Expense", "Income"):
        print("\nAccount %s categories (%d): %s" % (tab, len(ui_cats.get(tab, [])), ui_cats.get(tab, [])))
        need = sorted(set(t["category"] for t in importable if t["tab"] == tab))
        missing = [c for c in need if c not in ui_cats.get(tab, [])]
        print("CSV %s categories (%d): %s" % (tab, len(need), need))
        print("MISSING %s categories: %s" % (tab, missing or "none"))
    print("\n=== END SCAN ===\n")


def run_inspect(driver, what):
    ensure_output_dir()
    if what == "login":
        if is_logged_in(driver, SHORT_WAIT):
            print("Already logged in; cannot capture login DOM. Clear chrome-data to log out.")
            return
        # Wait for the SPA to render its login form.
        try:
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.XPATH, "//input")))
        except TimeoutException:
            pass
        time.sleep(2)
        path = os.path.join(OUTPUT_DIR, "login_dump.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print("Saved login DOM -> %s" % path)
        for inp in driver.find_elements(By.XPATH, "//input"):
            print("INPUT type=%r name=%r id=%r placeholder=%r displayed=%s" % (
                inp.get_attribute("type"), inp.get_attribute("name"),
                inp.get_attribute("id"), inp.get_attribute("placeholder"), inp.is_displayed()))
        for b in driver.find_elements(By.XPATH, "//button"):
            if b.is_displayed():
                print("BUTTON text=%r type=%r" % (b.text.strip(), b.get_attribute("type")))
    elif what == "dialog":
        login(driver)
        # Dump the post-login app shell so we can locate the add-transaction trigger.
        app_path = os.path.join(OUTPUT_DIR, "app_dump.html")
        with open(app_path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print("Saved post-login app DOM -> %s" % app_path)
        print("--- visible buttons on the app shell ---")
        for b in driver.find_elements(By.XPATH, "//button"):
            if b.is_displayed() and b.text.strip():
                print("BUTTON text=%r" % b.text.strip()[:60])
        # Best-effort: open the add-transaction dialog and dump it too.
        try:
            click_xpath(driver, find_first_xpath(driver, SEL["add_transaction"], timeout=10))
            time.sleep(2)
            path = os.path.join(OUTPUT_DIR, "dialog_dump.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            print("Saved add-transaction dialog DOM -> %s" % path)
        except TimeoutException:
            print("Could not find the add-transaction trigger with current selectors; "
                  "inspect app_dump.html / the button list above to repair SEL['add_transaction'].")

    elif what == "fields":
        login(driver)

        def dump(name):
            with open(os.path.join(OUTPUT_DIR, name), "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            print("  dumped %s" % name)

        def open_dialog():
            if not driver.find_elements(By.XPATH, SEL["active_dialog"]):
                click_xpath(driver, find_first_xpath(driver, SEL["add_transaction"], timeout=10))
            wait_present(driver, SEL["active_dialog"], 10)
            time.sleep(1)

        def close_overlays():
            body = driver.find_element(By.TAG_NAME, "body")
            for _ in range(2):
                body.send_keys(Keys.ESCAPE)
                time.sleep(0.8)

        # Wallet picker
        open_dialog()
        click_xpath(driver, SEL["wallet_trigger"])
        time.sleep(1.5)
        _shot(driver, "insp_wallet.png")
        dump("insp_wallet.html")
        print("  focus-wallet texts:",
              [e.text.strip() for e in driver.find_elements(By.XPATH, SEL["wallet_name_list"])
               if e.is_displayed()][:15])
        close_overlays()

        # Category picker (both tabs)
        open_dialog()
        click_xpath(driver, SEL["category_trigger"])
        time.sleep(1)
        _shot(driver, "insp_category.png")
        for tab in ("Expense", "Income"):
            try:
                click_xpath(driver, SEL["category_tab"].format(tab=tab), timeout=8)
                time.sleep(1)
                dump("insp_cat_%s.html" % tab)
            except Exception as e:
                print("  tab %s click failed: %s" % (tab, e))
        close_overlays()

        # Date picker
        open_dialog()
        click_xpath(driver, SEL["date_trigger"])
        time.sleep(1.5)
        _shot(driver, "insp_date.png")
        dump("insp_date.html")
        close_overlays()


# ============================ MAIN =====================================


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=DEFAULT_CSV)
    ap.add_argument("--scan", action="store_true", help="report missing wallets/categories and exit")
    ap.add_argument("--inspect", choices=["login", "dialog", "fields"],
                    help="dump DOM for selector repair")
    ap.add_argument("--limit", type=int, default=0, help="import at most N eligible rows (0 = all)")
    ap.add_argument("--wallet", help="only import rows for this wallet (testing)")
    ap.add_argument("--dry-run", action="store_true", help="parse + summarise, no browser")
    ap.add_argument("--keep-open", action="store_true", help="leave Chrome open at end")
    ap.add_argument("--shots", action="store_true", help="screenshot each filled dialog before saving")
    ap.add_argument("--retry-failed", action="store_true",
                    help="re-import rows from output/failed.csv (skips already-done ids)")
    args = ap.parse_args()

    ensure_output_dir()
    importable, transfers = load_rows(args.csv)
    if args.wallet:
        importable = [t for t in importable if t["wallet"] == args.wallet]
    write_skipped_transfers(transfers)

    print("Parsed %s: %d importable, %d transfers skipped." % (
        os.path.basename(args.csv), len(importable), len(transfers)))

    if args.dry_run:
        from collections import Counter
        print("By wallet:", dict(Counter(t["wallet"] for t in importable)))
        print("By tab:", dict(Counter(t["tab"] for t in importable)))
        print("Sample:", importable[0] if importable else None)
        return

    driver = init_driver()
    try:
        if args.inspect:
            run_inspect(driver, args.inspect)
            return

        login(driver)

        if args.scan:
            run_scan(driver, importable)
            return

        done = load_done_ids()

        if args.retry_failed:
            # Re-import only the rows that previously failed (skipping already-done ids).
            # Categories are already normalised in failed.csv; no re-finalize needed.
            failed_rows = load_failed_rows()
            todo = [t for t in failed_rows if t["id"] not in done]
            # Clear failed.csv so this run can write a fresh one.
            failed_path = os.path.join(OUTPUT_DIR, "failed.csv")
            if os.path.exists(failed_path):
                os.remove(failed_path)
            print("Retrying %d previously-failed rows (skipping %d already done)." % (
                len(todo), len(done)))
        else:
            # Finalize categories against the live account: any category not available in the
            # needed tab falls back to Other Income / Other Expense. Then gate rows on wallet
            # existence so we don't slow-fail on wallets that aren't created yet.
            avail_cats = read_ui_categories(driver)
            avail_wallets = set(read_ui_wallets(driver))
            n_changed = finalize_categories(importable, avail_cats)
            print("Category finalize: %d rows fell back to Other Income/Expense." % n_changed)

            eligible = [t for t in importable if t["id"] not in done]
            pending_wallet = [t for t in eligible if t["wallet"] not in avail_wallets]
            todo = [t for t in eligible if t["wallet"] in avail_wallets]
            if pending_wallet:
                mw = sorted({t["wallet"] for t in pending_wallet})
                print("Skipping %d rows whose wallet doesn't exist yet: %s "
                      "(create them, then rerun to import these)." % (len(pending_wallet), mw))

        if args.limit:
            todo = todo[:args.limit]
        print("To import this run: %d (already done: %d)" % (len(todo), len(done)))

        ok = fail = 0
        for i, tx in enumerate(todo, 1):
            label = "[%d/%d] id=%s %s | %s | %s | %s | %02d/%s/%d" % (
                i, len(todo), tx["id"], tx["wallet"], tx["tab"], tx["category"],
                tx["amount"], tx["day"], tx["month"], tx["year"])
            print(label)
            reason = None
            for attempt in (1, 2):
                try:
                    import_transaction(driver, tx, shots=args.shots)
                    mark_done(tx["id"])
                    ok += 1
                    reason = None
                    break
                except Exception as e:
                    msg = str(e).splitlines()[0].strip() if str(e).strip() else "(no message)"
                    reason = "%s: %s" % (type(e).__name__, msg[:200])
                    if attempt == 1:
                        print("   attempt 1 failed (%s); resetting + retrying..." % type(e).__name__)
                    # Reset UI: close any half-open picker/dialog before retry or next row.
                    try:
                        body = driver.find_element(By.TAG_NAME, "body")
                        body.send_keys(Keys.ESCAPE)
                        time.sleep(0.8)
                        body.send_keys(Keys.ESCAPE)
                        time.sleep(0.8)
                    except Exception:
                        pass
                    wait_invisible(driver, SEL["active_dialog"], 6)
                    time.sleep(0.5)
            if reason is not None:
                fail += 1
                print("   FAILED -> %s" % reason)
                log_failure(tx, reason)

        print("\nDone. Imported OK: %d, Failed: %d (see output/failed.csv)." % (ok, fail))
    finally:
        if not args.keep_open:
            try:
                driver.quit()
            except Exception:
                pass


if __name__ == "__main__":
    main()
