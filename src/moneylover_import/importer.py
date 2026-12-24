"""Match the rows to the account, leave out what is already there, and add the rest."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from difflib import get_close_matches
from typing import Any

from moneylover_import.client import MoneyLoverClient, MoneyLoverError
from moneylover_import.workbook import Row, WorkbookError

KIND_BY_TYPE = {1: "Income", 2: "Expense"}


@dataclass(frozen=True)
class Entry:
    row: Row
    wallet_id: str
    wallet: str
    category_id: str
    category: str
    kind: str

    @property
    def key(self) -> tuple:
        return (
            self.wallet_id,
            self.row.date,
            self.row.amount,
            self.category_id,
            _same(self.row.note),
        )


@dataclass
class Plan:
    to_add: list[Entry] = field(default_factory=list)
    already_there: list[Entry] = field(default_factory=list)
    lookalikes: set[str] = field(default_factory=set)  # Row.where of rows to look at twice


def _same(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _suggest(name: str, options: list[str]) -> str:
    close = get_close_matches(name.casefold(), [o.casefold() for o in options], n=3, cutoff=0.5)
    names = [o for o in options if o.casefold() in close]
    return f" Did you mean: {', '.join(names)}?" if names else ""


def match_rows(client: MoneyLoverClient, rows: list[Row]) -> list[Entry]:
    wallets = client.wallets()
    wallet_names = [w["name"] for w in wallets]
    categories: dict[str, list[dict[str, Any]]] = {}
    entries: list[Entry] = []
    problems: list[str] = []
    for row in rows:
        found = [w for w in wallets if _same(w["name"]) == _same(row.wallet)]
        if len(found) != 1:
            why = "two wallets have this name" if found else "not in your account"
            hint = "" if found else f" Your wallets: {', '.join(wallet_names)}"
            problems.append(f"{row.where}: wallet {row.wallet!r}: {why}.{hint}")
            continue
        wallet = found[0]
        if wallet["_id"] not in categories:
            categories[wallet["_id"]] = [
                c for c in client.categories(wallet["_id"]) if c.get("type") in KIND_BY_TYPE
            ]
        options = categories[wallet["_id"]]
        matches = [c for c in options if _same(c["name"]) == _same(row.category)]
        kinds = {KIND_BY_TYPE[c["type"]] for c in matches}
        if row.kind:
            matches = [c for c in matches if KIND_BY_TYPE[c["type"]] == row.kind]
        if len(matches) == 1:
            category = matches[0]
            entries.append(
                Entry(
                    row,
                    wallet["_id"],
                    wallet["name"],
                    category["_id"],
                    category["name"],
                    KIND_BY_TYPE[category["type"]],
                )
            )
        elif len(kinds) > 1 and not row.kind:
            problems.append(
                f"{row.where}: {row.category!r} is both an expense and an income category. "
                f"Write Expense|{row.category} or Income|{row.category}"
            )
        elif matches:
            problems.append(f"{row.where}: two categories are called {row.category!r}")
        elif kinds:
            problems.append(f"{row.where}: {row.category!r} is not an {row.kind} category")
        else:
            hint = _suggest(row.category, [c["name"] for c in options])
            problems.append(f"{row.where}: no category {row.category!r} in {wallet['name']}.{hint}")
    if problems:
        raise WorkbookError(problems)
    return entries


def _day(text: str) -> date:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None or moment.astimezone(timezone.utc).time() == datetime.min.time():
        return moment.date()  # saved as a plain day
    return moment.astimezone().date()  # saved as a moment, so the day on this computer


def _existing(client: MoneyLoverClient, entries: list[Entry]) -> list[tuple]:
    """Each transaction already in Money Lover, in the same shape as Entry.key."""
    keys = []
    for wallet_id in {e.wallet_id for e in entries}:
        days = [e.row.date for e in entries if e.wallet_id == wallet_id]
        start, end = min(days) - timedelta(days=1), max(days) + timedelta(days=1)
        for found in client.transactions(wallet_id, start, end):
            try:
                amount = abs(round(Decimal(str(found["amount"])), 3))
                category = found["category"]
                category_id = category["_id"] if isinstance(category, dict) else category
                day = _day(found["displayDate"])
            except (KeyError, TypeError, ValueError, InvalidOperation):
                raise MoneyLoverError(
                    "Money Lover sent a transaction this tool cannot read, "
                    "so it cannot tell what is already there"
                ) from None
            keys.append((wallet_id, day, amount, category_id, _same(found.get("note"))))
    return keys


def make_plan(client: MoneyLoverClient, entries: list[Entry]) -> Plan:
    plan = Plan()
    if not entries:
        return plan
    # Counted, so that two equal coffees on one day are both kept.
    remaining = Counter(_existing(client, entries))
    for entry in entries:
        if remaining[entry.key] > 0:
            remaining[entry.key] -= 1
            plan.already_there.append(entry)
        else:
            plan.to_add.append(entry)
    unmatched = {key[:3] for key, count in remaining.items() if count > 0}
    plan.lookalikes = {e.row.where for e in plan.to_add if e.key[:3] in unmatched}
    return plan


def add_all(
    client: MoneyLoverClient, entries: list[Entry], progress: Callable[[int, Entry], None]
) -> list[Entry]:
    """Add the entries, and return those that Money Lover does not show afterwards.

    A failed request is never sent twice, because the first one may have been saved.
    Running the import again is safe: it leaves out what is already there.
    """
    if not entries:
        return []
    before = Counter(_existing(client, entries))
    for number, entry in enumerate(entries, start=1):
        row = entry.row
        client.add(entry.wallet_id, entry.category_id, row.amount, row.note, row.date)
        progress(number, entry)
        if number == 1 and _missing(client, entries[:1], before):
            return entries[:1]  # do not repeat a mistake for the whole file
    return _missing(client, entries, before)


def _missing(client: MoneyLoverClient, entries: list[Entry], before: Counter) -> list[Entry]:
    new = Counter(_existing(client, entries))
    new.subtract(before)
    missing = []
    for entry in entries:
        if new[entry.key] > 0:
            new[entry.key] -= 1
        else:
            missing.append(entry)
    return missing
