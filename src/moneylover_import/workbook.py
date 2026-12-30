"""Read the Excel file. Nothing here talks to Money Lover."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

TEMPLATE_COLUMNS = ("Date", "Wallet", "Category", "Amount", "Note")
AMOUNT_COLUMNS = ("amount", "change", "withdraw", "deposit")
DATE_FORMATS = ("%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%Y-%m-%d")
KINDS = {"expense": "Expense", "income": "Income"}

# "1,200.50" and "1200.5" are clear. "1.200,50" is not, so it is refused, not guessed.
AMOUNT_PATTERN = re.compile(r"[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")


class WorkbookError(ValueError):
    """The file cannot be imported as it is. Holds one line for each problem."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Row:
    where: str  # "Sheet1 row 4", for messages
    date: date
    wallet: str
    category: str
    kind: str | None  # "Expense", "Income", or None when the file does not say
    amount: Decimal
    note: str


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def parse_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    if not text:
        raise ValueError("Date is empty")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Date {text!r} is not clear. Write it like 31/12/2026")


def parse_number(value: Any) -> Decimal | None:
    if value is None or _text(value) == "":
        return None
    if isinstance(value, bool) or not AMOUNT_PATTERN.fullmatch(_text(value)):
        if not isinstance(value, float):
            raise ValueError(f"Amount {_text(value)!r} is not a plain number like 1200.50")
    # Excel keeps 0.1 + 0.2 as 0.30000000000000004; three places covers every currency.
    return round(Decimal(_text(value).replace(",", "")), 3)


def parse_amount(cells: dict[str, Any]) -> tuple[Decimal, str | None]:
    """Return the amount without its sign, and what the file says about its kind."""
    kind = None
    amount = parse_number(cells.get("amount"))
    if amount is None:
        amount = parse_number(cells.get("change"))
    if amount is not None:
        kind = "Expense" if amount < 0 else None
    else:
        withdraw = parse_number(cells.get("withdraw"))
        deposit = parse_number(cells.get("deposit"))
        if withdraw and deposit:
            raise ValueError("Both Withdraw and Deposit are filled in")
        if withdraw:
            amount, kind = withdraw, "Expense"
        elif deposit:
            amount, kind = deposit, "Income"
    if not amount:
        raise ValueError("Amount is empty or zero")
    return abs(amount), kind


def parse_category(value: Any) -> tuple[str, str | None]:
    """Accept "Transportation" and the older "Expense|Transportation"."""
    text = _text(value)
    if not text:
        raise ValueError("Category is empty")
    if "|" in text:
        prefix, name = (part.strip() for part in text.split("|", 1))
        kind = KINDS.get(prefix.lower())
        if kind is None or not name:
            raise ValueError(f"Category {text!r} should look like Expense|Transportation")
        return name, kind
    return text, None


def parse_row(where: str, sheet: str, cells: dict[str, Any]) -> Row:
    amount, amount_kind = parse_amount(cells)
    category, category_kind = parse_category(cells.get("category"))
    if amount_kind and category_kind and amount_kind != category_kind:
        raise ValueError(
            f"The amount looks like {amount_kind}, but the category says {category_kind}"
        )
    return Row(
        where=where,
        date=parse_date(cells.get("date")),
        wallet=_text(cells.get("wallet")) or sheet,
        category=category,
        kind=category_kind or amount_kind,
        amount=amount,
        note=_text(cells.get("note")),
    )


def read_rows(path: Path) -> list[Row]:
    """Read every sheet, and report every problem at once instead of the first one."""
    try:
        book = load_workbook(path, data_only=True)
    except (InvalidFileException, BadZipFile):
        raise WorkbookError([f"{path.name} is not an Excel .xlsx file"]) from None
    rows: list[Row] = []
    problems: list[str] = []
    for sheet in book.worksheets:
        lines = sheet.iter_rows(values_only=True)
        header = [_text(cell).lower() for cell in next(lines, ())]
        if not any(header):
            continue
        missing = [name.title() for name in ("date", "category", "note") if name not in header]
        if not set(header) & set(AMOUNT_COLUMNS):
            missing.append("Amount")
        if missing:
            problems.append(f"{sheet.title}: the first row has no column {', '.join(missing)}")
            continue
        for number, line in enumerate(lines, start=2):
            if not any(_text(cell) for cell in line):
                continue
            where = f"{sheet.title} row {number}"
            try:
                rows.append(parse_row(where, sheet.title, dict(zip(header, line))))
            except ValueError as exc:
                problems.append(f"{where}: {exc}")
    if problems:
        raise WorkbookError(problems)
    return rows


def create_template(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Transactions"
    sheet.append(TEMPLATE_COLUMNS)
    for index, width in enumerate((14, 20, 26, 12, 40), start=1):
        sheet.cell(row=1, column=index).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(index)].width = width
    for number in range(2, 502):
        sheet.cell(row=number, column=1).number_format = "dd/mm/yyyy"
    sheet.freeze_panes = "A2"
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
