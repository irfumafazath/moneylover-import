from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from contextlib import suppress
from decimal import Decimal
from getpass import getpass
from pathlib import Path

from moneylover_import.client import MoneyLoverClient, MoneyLoverError, SiteUnavailable, plain
from moneylover_import.importer import KIND_BY_TYPE, Entry, add_all, make_plan, match_rows
from moneylover_import.workbook import WorkbookError, create_template, read_rows

DEFAULT_WORKBOOK = Path("data/transactions.xlsx")


TOKEN_HELP = """
Sign in through your browser instead:
  1. In Chrome or Edge on this computer, sign in at https://web.moneylover.me/
  2. Press F12, open Network, then press F5 to reload the page.
  3. Click the request named "info" or "list". Under Request Headers, find
     Authorization and copy the long text after the word AuthJWT.
  4. Paste it here. Treat it like a password, and never send it to anyone.
"""


def sign_in(client: MoneyLoverClient) -> None:
    print("Sign in to Money Lover. Nothing you type here is saved.")
    email = input("Email (or press Enter if you use Google or Apple): ").strip()
    if email:
        try:
            client.login(email, getpass("Password (it stays hidden as you type): "))
            return
        except SiteUnavailable:
            raise
        except MoneyLoverError as exc:
            print(f"\n{exc}.")
            print("If they are right, Money Lover may only allow signing in from a browser,")
            print("because its Log In page checks that a person is there.")
    print(TOKEN_HELP)
    client.use_token(getpass("Paste it (it stays hidden), then press Enter: "))


def show(entry: Entry) -> str:
    sign = "-" if entry.kind == "Expense" else "+"
    note = f"  {entry.row.note}" if entry.row.note else ""
    amount = sign + plain(entry.row.amount)
    return f"  {entry.row.date:%d %b %Y}  {entry.wallet}  {entry.category}  {amount}{note}"


def list_names(client: MoneyLoverClient) -> None:
    for wallet in client.wallets():
        print(f"\nWallet: {wallet['name']}")
        names = defaultdict(list)
        for category in client.categories(wallet["_id"]):
            names[KIND_BY_TYPE.get(category.get("type"))].append(category["name"])
        for kind in ("Expense", "Income"):
            print(f"  {kind}: {', '.join(sorted(names[kind]))}")


def import_file(client: MoneyLoverClient, path: Path, check_only: bool) -> int:
    rows = read_rows(path)
    if not rows:
        print(f"{path} has no transactions yet. Fill it in, save it, and run this again.")
        return 1
    print(f"Read {len(rows)} transactions from {path}.")
    sign_in(client)
    plan = make_plan(client, match_rows(client, rows))

    if plan.already_there:
        print(f"\nAlready in Money Lover, so left out ({len(plan.already_there)}):")
        for entry in plan.already_there:
            print(show(entry))
    if not plan.to_add:
        print("\nNothing new to add.")
        return 0
    print(f"\nTo add ({len(plan.to_add)}):")
    totals: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for entry in plan.to_add:
        twice = (
            "  <- same day and amount is already there"
            if entry.row.where in plan.lookalikes
            else ""
        )
        print(show(entry) + twice)
        totals[entry.wallet, entry.kind] += entry.row.amount
    for (wallet, kind), total in sorted(totals.items()):
        print(f"  Total {kind.lower()} in {wallet}: {plain(total)}")
    if check_only:
        print("\nThis was only a check. Nothing was added.")
        return 0
    if input("\nAdd these to Money Lover? Type yes: ").strip().lower() not in ("yes", "y"):
        print("Nothing was added.")
        return 0

    count = len(plan.to_add)
    missing = add_all(client, plan.to_add, lambda n, _: print(f"  Sent {n} of {count}"))
    if missing:
        print("\nMoney Lover does not show these after sending them:")
        for entry in missing:
            print(show(entry))
        print("Check them in the app before you run this again.")
        return 1
    print(f"\nDone. Money Lover shows all {count}. Sync the app on your phone to see them.")
    return 0


def main(argv: list[str] | None = None, client: MoneyLoverClient | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # wallet names in any script
    parser = argparse.ArgumentParser(description="Add transactions from Excel to Money Lover")
    parser.add_argument("workbook", nargs="?", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument(
        "--check", action="store_true", help="show what would be added, add nothing"
    )
    parser.add_argument("--list", action="store_true", help="show your wallets and categories")
    args = parser.parse_args(argv)
    client = client or MoneyLoverClient()

    try:
        if args.list:
            sign_in(client)
            list_names(client)
            return 0
        if not args.workbook.exists():
            if args.workbook != DEFAULT_WORKBOOK:
                print(f"There is no file {args.workbook}")
                return 1
            create_template(args.workbook)
            print(f"Made an empty file for you: {args.workbook.resolve()}")
            print("Fill it in, save it, close Excel, and run this again.")
            if hasattr(os, "startfile"):
                with suppress(OSError):  # no program for Excel files on this PC
                    os.startfile(args.workbook.resolve())
            return 0
        return import_file(client, args.workbook, args.check)
    except WorkbookError as exc:
        print("\nNothing was added. Fix these in the file and run this again:")
        for problem in exc.problems:
            print(f"  {problem}")
    except PermissionError:
        print(f"Close {args.workbook} in Excel and run this again.")
    except SiteUnavailable as exc:
        print(f"\nStopped: {exc}.")
        print("Open https://web.moneylover.me/ in a browser. If it does not load there either,")
        print("Money Lover's website is down, and this can only work once it is back.")
        print("Running this again later is safe: it leaves out what is already there.")
    except MoneyLoverError as exc:
        print(f"\nStopped: {exc}.")
        print("Running this again is safe: it leaves out what is already there.")
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
