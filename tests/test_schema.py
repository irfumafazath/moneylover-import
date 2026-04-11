from datetime import datetime

import pandas as pd
import pytest

from moneylover_import.schema import (
    ValidationError,
    parse_amount,
    parse_category,
    parse_date,
    parse_transaction,
    validate_required_columns,
)


def test_parse_date_multiple_formats():
    assert parse_date("31/12/2023") == datetime(2023, 12, 31)
    assert parse_date("12-Jun-2022") == datetime(2022, 6, 12)
    assert parse_date("2023-01-05") == datetime(2023, 1, 5)


def test_parse_date_invalid():
    with pytest.raises(ValidationError):
        parse_date("06-12-2023")


def test_parse_amount_prefers_change_and_abs():
    row = pd.Series({"Change": -1000, "Withdraw": 10, "Deposit": 20})
    assert parse_amount(row) == "1000"


def test_parse_amount_handles_comma():
    row = pd.Series({"Withdraw": "1,200.50"})
    assert parse_amount(row) == "1200.50"


def test_parse_amount_rejects_empty():
    row = pd.Series({"Withdraw": 0, "Deposit": 0})
    with pytest.raises(ValidationError):
        parse_amount(row)


def test_parse_category_validation():
    parsed = parse_category("Expense|Bills & Utilities")
    assert parsed.title == "Expense"
    with pytest.raises(ValidationError):
        parse_category("Expense")


def test_validate_required_columns():
    df = pd.DataFrame([
        {
            "Date": "01/01/2024",
            "Category": "Expense|Food & Beverage",
            "Note": "A",
            "Change": 10,
        }
    ])
    validate_required_columns(df, "Wallet")

    with pytest.raises(ValidationError):
        validate_required_columns(pd.DataFrame([{"Date": "x"}]), "Wallet")


def test_parse_transaction_nan_note():
    row = pd.Series(
        {
            "Date": "01/01/2024",
            "Category": "Income|Salary",
            "Note": None,
            "Deposit": 2200,
        }
    )
    tx = parse_transaction(row)
    assert tx.note == ""
    assert tx.amount == "2200"
