"""Dry-run a workbook: check it and print the transactions it holds.

Nothing is sent to Money Lover, and no sign-in is needed. Wallet and category
names are only compared with your account by `--check` in the importer itself.

    python examples/check_workbook.py data/transactions.xlsx
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the package importable when the repo is used without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from moneylover_import.workbook import WorkbookError, read_rows  # noqa: E402


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "data/transactions.xlsx")

    try:
        rows = read_rows(path)
    except (FileNotFoundError, WorkbookError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"{'wallet':<12} {'date':<11} {'type':<8} {'category':<22} {'amount':>10}  note")
    for row in rows:
        print(
            f"{row.wallet:<12} {row.date:%d/%m/%Y}  {row.kind or '?':<8} "
            f"{row.category:<22} {row.amount:>10.2f}  {row.note}"
        )

    print(f"\n{len(rows)} transaction(s) - workbook is valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
