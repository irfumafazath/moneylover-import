SELECTORS = {
    "login_email": '//*[@id="input-26"]',
    "login_password": '//*[@type="password"]',
    "login_button": '//*[@id="app-wrap"]/div/div[2]/div/div[2]/div[3]/form/button',
    "add_transaction": '//button[.//*[contains(text(), "Add transaction")]]',
    "wallet_dropdown": '(//*[@title="Wallet"]/div[contains(@class, "search-border")])[2]',
    "category_dropdown": '(//*[@title="Category"]/div[contains(@class, "search-border")])[2]',
    "date_dropdown": '(//*[@title="Date"]/div[contains(@class, "search-border")])[2]',
    "date_year_toggle": (
        '//div[contains(@class, "picker-date")]'
        '//div[contains(@class, "v-date-picker-title__year")]'
    ),
    "amount_input": (
        '//div[contains(@class, "v-dialog--active")]//div[contains(@class, "amount")]//input'
    ),
    "note_input": (
        '//div[contains(@class, "v-dialog--active")]//div[contains(@class, "note")]//input'
    ),
    "save_button": (
        '//div[contains(@class, "v-dialog--active")]'
        '//div[contains(@class, "transaction-dialog")]'
        '//div[contains(@class, "transaction-action")]'
        '//button[contains(@class, "done")]'
    ),
}


def wallet_option(wallet: str) -> str:
    return (
        f'//div[contains(@class, "focus-wallet") and '
        f'.//*[contains(text(), "{wallet}")]]'
    )


def category_tab(title: str) -> str:
    return f'//div[contains(@class, "tab-item") and .//*[contains(text(), "{title}")]]'


def category_option(tab_id: int, category: str) -> str:
    return (
        f'//div[@id="tab-{tab_id}"]//div[(contains(@class, "category-item") '
        f'or contains(@class, "child-category-item")) and '
        f'.//*[contains(text(), "{category}")]]'
    )


def year_option(year: int) -> str:
    return f'//ul[contains(@class, "v-date-picker-years")]//li[contains(text(), "{year}")]'


def month_option(month: str) -> str:
    return f'//*[text()="{month}"]/..'


def day_option(day: int) -> str:
    return f'//*[contains(@class, "v-date-picker-table--date")]//*[text()="{day}"]/..'
