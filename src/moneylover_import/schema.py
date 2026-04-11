from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd

VALID_CATEGORIES = {
    "Food & Beverage",
    "Restaurants",
    "Café",
    "Bills & Utilities",
    "Phone Bill",
    "Water Bill",
    "Electricity Bill",
    "Gas Bill",
    "Television Bill",
    "Internet Bill",
    "Rentals",
    "Transportation",
    "Taxi",
    "Parking Fees",
    "Petrol",
    "Maintenance",
    "Shopping",
    "Clothing",
    "Footwear",
    "Accessories",
    "Electronics",
    "Friends & Lover",
    "Entertainment",
    "Movies",
    "Games",
    "Travel",
    "Health & Fitness",
    "Sports",
    "Doctor",
    "Pharmacy",
    "Personal Care",
    "Gifts & Donations",
    "Marriage",
    "Funeral",
    "Charity",
    "Family",
    "Children & Babies",
    "Home Improvement",
    "Home Services",
    "Pets",
    "Education",
    "Books",
    "Investment",
    "Business",
    "Insurances",
    "Fees & Charges",
    "Withdrawal",
    "Other Expense",
    "Award",
    "Interest Money",
    "Salary",
    "Gifts",
    "Selling",
    "Other Income",
}
VALID_TITLES = {"Expense", "Income"}


@dataclass(frozen=True)
class ParsedCategory:
    title: str
    category: str


@dataclass(frozen=True)
class ParsedTransaction:
    date: datetime
    title: str
    category: str
    note: str
    amount: str


class ValidationError(ValueError):
    """Raised when the input workbook shape/content is invalid."""


def parse_date(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value

    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()

    if value is None or (isinstance(value, float) and math.isnan(value)):
        raise ValidationError("Date is empty")

    text = str(value).strip()
    for fmt in ("%d/%m/%Y", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    raise ValidationError(f"Unsupported date format: {value!r}")


def _to_decimal(raw: Any) -> Decimal | None:
    if raw is None:
        return None
    if isinstance(raw, float) and math.isnan(raw):
        return None

    cleaned = str(raw).replace(",", "").strip()
    if cleaned == "":
        return None

    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValidationError(f"Invalid numeric amount: {raw!r}") from exc


def parse_amount(row: pd.Series) -> str:
    change = _to_decimal(row.get("Change"))
    if change is not None:
        return str(abs(change))

    withdraw = _to_decimal(row.get("Withdraw"))
    deposit = _to_decimal(row.get("Deposit"))

    if withdraw is not None and withdraw > 0:
        return str(withdraw)
    if deposit is not None and deposit > 0:
        return str(deposit)

    raise ValidationError(
        "Amount columns are empty/invalid. Provide Change or positive Withdraw/Deposit."
    )


def parse_category(raw: Any) -> ParsedCategory:
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        raise ValidationError("Category is empty")

    parts = [part.strip() for part in str(raw).split("|", 1)]
    if len(parts) != 2:
        raise ValidationError(
            "Category must have the format 'Expense|Category' or 'Income|Category'"
        )

    title, category = parts
    if title not in VALID_TITLES:
        raise ValidationError(f"Invalid title: {title}")
    if category not in VALID_CATEGORIES:
        raise ValidationError(f"Invalid category: {category}")

    return ParsedCategory(title=title, category=category)


def validate_required_columns(df: pd.DataFrame, sheet: str) -> None:
    required = {"Date", "Category", "Note"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValidationError(f"Sheet '{sheet}' missing required columns: {', '.join(missing)}")

    amount_columns = {"Change", "Withdraw", "Deposit"}
    if not (set(df.columns) & amount_columns):
        raise ValidationError(
            f"Sheet '{sheet}' needs at least one amount column: Change, Withdraw, Deposit"
        )


def parse_transaction(row: pd.Series) -> ParsedTransaction:
    parsed_category = parse_category(row.get("Category"))
    note = "" if row.get("Note") is None else str(row.get("Note"))

    return ParsedTransaction(
        date=parse_date(row.get("Date")),
        title=parsed_category.title,
        category=parsed_category.category,
        note=note,
        amount=parse_amount(row),
    )
