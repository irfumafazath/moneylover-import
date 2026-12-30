"""Dry-run a workbook: validate it and print the transactions it would create.

Nothing is sent to Money Lover and no browser is opened.

    python examples/check_workbook.py data/transactions.xlsx
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the package importable when the repo is used without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from moneylover_import.importer import read_workbook  # noqa: E402
from moneylover_import.schema import ValidationError, parse_transaction  # noqa: E402


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "data/transactions.xlsx")

    try:
        workbook = read_workbook(path)
        rows = [
            (wallet, index + 2, parse_transaction(row))
            for wallet, frame in workbook.items()
            for index, row in frame.iterrows()
        ]
    except (FileNotFoundError, ValidationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(
        f"{'sheet':<12} {'row':>4} {'date':<11} {'type':<8} {'category':<22} {'amount':>10}  note"
    )
    for wallet, row_number, tx in rows:
        print(
            f"{wallet:<12} {row_number:>4} {tx.date.strftime('%d/%m/%Y'):<11} "
            f"{tx.title:<8} {tx.category:<22} {float(tx.amount):>10.2f}  {tx.note}"
        )

    print(f"\n{len(rows)} transaction(s) in {len(workbook)} sheet(s) - workbook is valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
