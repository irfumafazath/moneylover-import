from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from moneylover_import.workbook import (
    WorkbookError,
    create_template,
    parse_amount,
    parse_date,
    read_rows,
)


def save(path, *rows, title="Cash"):
    book = Workbook()
    book.active.title = title
    for row in rows:
        book.active.append(row)
    book.save(path)
    return path


@pytest.mark.parametrize(
    "value",
    ["31/12/2026", "31-Dec-2026", "31 Dec 2026", "2026-12-31", datetime(2026, 12, 31, 9)],
)
def test_dates(value):
    assert parse_date(value) == date(2026, 12, 31)


def test_unclear_date_is_refused():
    with pytest.raises(ValueError, match="not clear"):
        parse_date("12.31.2026")


@pytest.mark.parametrize(
    ("cells", "expected"),
    [
        ({"amount": 12.5}, (Decimal("12.5"), None)),
        ({"amount": "1,200.50"}, (Decimal("1200.5"), None)),
        ({"amount": 0.1 + 0.2}, (Decimal("0.3"), None)),
        ({"change": -1000}, (Decimal(1000), "Expense")),
        ({"withdraw": 5, "deposit": 0}, (Decimal(5), "Expense")),
        ({"deposit": "7"}, (Decimal(7), "Income")),
    ],
)
def test_amounts(cells, expected):
    assert parse_amount(cells) == expected


@pytest.mark.parametrize("value", ["1.200,50", "SAR 12", "12,5", 0, None, True])
def test_unclear_amount_is_refused(value):
    with pytest.raises(ValueError):
        parse_amount({"amount": value})


def test_old_layout_still_works_and_empty_note_stays_empty(tmp_path):
    path = save(
        tmp_path / "old.xlsx",
        ["Date", "Category", "Note", "Change"],
        ["31/12/2023", "Expense|Bills & Utilities", None, -1000],
        [None, None, None, None],
    )
    (row,) = read_rows(path)
    assert (row.wallet, row.category, row.kind) == ("Cash", "Bills & Utilities", "Expense")
    assert row.note == ""


def test_every_problem_is_reported_at_once(tmp_path):
    path = save(
        tmp_path / "bad.xlsx",
        ["Date", "Category", "Amount", "Note"],
        ["soon", "Food", 1],
        ["01/12/2026", "Food", 1],
        ["01/12/2026", None, 1],
    )
    with pytest.raises(WorkbookError) as caught:
        read_rows(path)
    assert [p.split(":")[0] for p in caught.value.problems] == ["Cash row 2", "Cash row 4"]


def test_missing_columns_and_wrong_file(tmp_path):
    with pytest.raises(WorkbookError, match="no column Date, Note, Amount"):
        read_rows(save(tmp_path / "a.xlsx", ["Category"], ["Food"]))
    (tmp_path / "b.xlsx").write_text("Date,Amount")
    with pytest.raises(WorkbookError, match="not an Excel"):
        read_rows(tmp_path / "b.xlsx")


def test_template_can_be_filled_and_read(tmp_path):
    path = tmp_path / "data" / "transactions.xlsx"
    create_template(path)
    assert read_rows(path) == []
    book = load_workbook(path)
    for column, value in enumerate([datetime(2026, 12, 24), "Bank", "Food", 9, "Tea"], start=1):
        book.active.cell(row=2, column=column, value=value)
    book.save(path)
    (row,) = read_rows(path)
    assert (row.date, row.wallet, row.note) == (date(2026, 12, 24), "Bank", "Tea")


def test_examples():
    examples = Path(__file__).parents[1] / "examples"
    assert len(read_rows(examples / "sample_workbook.xlsx")) == 9
    with pytest.raises(WorkbookError, match="Cash: the first row has no column Note"):
        read_rows(examples / "broken_workbook.xlsx")
