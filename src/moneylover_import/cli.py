from __future__ import annotations

import argparse
from pathlib import Path

from moneylover_import.importer import run_import


def main() -> None:
    parser = argparse.ArgumentParser(description="Import transactions to Money Lover")
    parser.add_argument(
        "--workbook",
        default="data/transactions.xlsx",
        type=Path,
        help="Path to Excel workbook (default: data/transactions.xlsx)",
    )
    args = parser.parse_args()

    run_import(args.workbook)


if __name__ == "__main__":
    main()
