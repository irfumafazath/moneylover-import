# Import transactions to Money Lover web

A Selenium script that bulk-imports transactions into the [Money Lover](https://web.moneylover.me/)
web app by automating the "Add transaction" dialog.

This is a modernized fork of the original script. The original was pinned to Chrome 98 and an
old Selenium API and no longer runs on current browsers. This version:

- **Works with current Chrome + Selenium 4.x** (no version pin; Selenium Manager auto-resolves
  the driver for your installed Chrome).
- **Reads Money Lover's own CSV export format** instead of a per-wallet `.xlsx`
  (columns: `ID, Note, Amount, Category, Account, Currency, Date, Event, Exclude Report`).
- **Robust login** (stable selectors; reuses a persisted browser session; waits for manual
  2FA if needed).
- **Auto-handles the "Device limit exceeded" gate** (removes one old web session) — at login
  *and* if it reappears mid-run.
- **Resilient for large imports**: resumable (`output/done.log`), per-row retry, and failures
  logged to `output/failed.csv`.
- **Pre-flight scan** that reports any wallet/category in your CSV that doesn't exist in your
  account *before* importing.

## How the CSV is interpreted

| CSV field | Used for |
|-----------|----------|
| `Amount`  | Sign decides the tab: negative → **Expense**, positive → **Income**. The absolute value is entered. |
| `Account` | The **wallet** (must already exist in your account; it determines the currency). |
| `Category`| The category. Must exist in the matching Expense/Income tab. |
| `Date`    | `dd/mm/yyyy` (also accepts `dd-Mon-yyyy`). |
| `Note`    | The note (Money Lover caps notes at 140 chars). |

Two `Category` values are handled specially:

- **`Incoming transfer` / `Outgoing transfer`** are **skipped** (the UI cannot create real
  transfers) and written to `output/skipped_transfers.csv` for you to add manually.
- **`Uncategorized`**, or any category that doesn't exist in the needed tab, falls back to
  **`Other Income` / `Other Expense`** (by sign).

Optional category remaps can be configured in the `CATEGORY_REMAP` dict near the top of
`src/import_transactions.py`.

## Setup

Requires Python 3.9+ and Google Chrome.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill in your Money Lover email/password
```

## Usage

```bash
# Parse + summarise the CSV without opening a browser
python src/import_transactions.py --dry-run --csv path/to/MoneyLover-export.csv

# Report which wallets/categories from the CSV are missing in your account
python src/import_transactions.py --scan --csv path/to/MoneyLover-export.csv

# Import the first N rows only (handy for a test run)
python src/import_transactions.py --limit 5 --csv path/to/MoneyLover-export.csv

# Import everything (resumable — rerun to continue after an interruption)
python src/import_transactions.py --csv path/to/MoneyLover-export.csv

# Re-attempt only the rows in output/failed.csv
python src/import_transactions.py --retry-failed
```

On the first run a Chrome window opens and logs in; the session is saved under
`CHROME_USER_DATA_DIR`, so later runs skip the login. If your account hits the device limit, the
script removes one old **web** session automatically (it never removes your phones).

## Notes & limitations

- Transfers are not created (Money Lover transfers are a special type); they're exported to
  `output/skipped_transfers.csv` for manual entry.
- Importing writes real transactions to your account — start with `--limit` and `--scan`.
- The original Docker / `docker-compose` path is kept but untested against the current site.
