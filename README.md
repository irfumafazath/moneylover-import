# moneylover-import

Bulk-import transactions into [Money Lover Web](https://web.moneylover.me/) from an Excel workbook, driven by Selenium.

Money Lover Web has no import: every entry is typed in by hand. This tool reads a workbook where each sheet is one of your wallets, checks every row, then signs in to the web app and creates the transactions one by one - wallet, category, date, amount, note.

## Who it is for

People who already track spending in Money Lover and have their transactions somewhere else: a bank statement parsed into a spreadsheet, a card export, or a ledger built up while catching up on old months. It suits one-off or monthly batches of a few dozen to a few hundred rows, run from your own machine on your own account.

It is not a sync tool and it is not for your daily coffee. It opens a browser, types, clicks Save, and stops.

## Requirements

- Python 3.9 or newer
- Google Chrome or Chromium on the machine that runs it (Selenium 4 fetches a matching driver itself)
- A Money Lover account that signs in with email and password only. The script fills those two fields, so an account with two-factor auth or a CAPTCHA will not get past the login screen.
- The Money Lover web UI in English (the selectors match English labels and month names)

Docker and Docker Compose are optional, for running the browser in a container.

## Install

```bash
git clone https://github.com/irfumafazath/moneylover-import.git
cd moneylover-import
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Or install it as a package, which also gives you a `moneylover-import` command:

```bash
pip install -e .
moneylover-import --workbook data/transactions.xlsx
```

Then create your local config and a place for your data:

```bash
cp .env.example .env             # fill in your Money Lover email and password
mkdir -p data                    # your workbook lives here and is git-ignored
```

## Quick start

1. Copy the example workbook and edit it:

   ```bash
   cp examples/sample_workbook.xlsx data/transactions.xlsx
   ```

2. Check it without touching Money Lover:

   ```bash
   python examples/check_workbook.py data/transactions.xlsx
   ```

3. Import it:

   ```bash
   python src/import_transactions.py --workbook data/transactions.xlsx
   ```

![The example workbook](docs/workbook.png)

*`examples/sample_workbook.xlsx`: one sheet per wallet, one row per transaction.*

![Test suite and a dry run in the terminal](docs/demo.gif)

*A dry run on the example workbook, a workbook with a missing column rejected before any browser opens, and the test suite. Terminal output replayed from a real run.*

## Workbook format

One sheet per wallet. **The sheet name must match a wallet name in Money Lover exactly**, otherwise the wallet cannot be picked and the run stops.

Columns:

| Column | Required | Notes |
| --- | --- | --- |
| `Date` | yes | `dd/mm/YYYY`, `dd-Mon-YYYY` or `YYYY-mm-dd`. Excel date cells work too. |
| `Category` | yes | `Expense\|<Category>` or `Income\|<Category>`, using Money Lover's own category names, e.g. `Expense\|Bills & Utilities`. |
| `Note` | yes | Free text. May be empty, but the column has to exist. |
| `Change` | one of the three | Signed amount. The absolute value is used. |
| `Withdraw` | one of the three | Positive expense amount. |
| `Deposit` | one of the three | Positive income amount. |

`Change` wins when it is present. The amount is typed into Money Lover as a plain number with a dot decimal separator.

Example rows:

| Date | Category | Note | Change |
| --- | --- | --- | --- |
| 31/12/2023 | Expense\|Bills & Utilities | Electricity bill | -210.75 |
| 05/01/2024 | Expense\|Petrol | Petrol, full tank | -95 |
| 20/01/2024 | Income\|Salary | January salary | 8500 |

Every sheet's columns are checked before the browser opens, and each row is checked as it is created: the `Expense|` / `Income|` prefix, a known category, a parseable date and a non-empty amount. A bad row stops the run where it is, and everything before it is already in Money Lover - the last `wallet-row` line printed tells you which row broke. Run the dry run first and that does not happen.

**Transfers between wallets are not supported.** Neither are receipt images or transaction tags. Keep those out of the workbook and enter them yourself.

## Dry run

`examples/check_workbook.py` uses the same validation code as the importer and prints the rows it would create. No browser, no login, no writes:

```bash
python examples/check_workbook.py data/transactions.xlsx
```

```
sheet         row date        type     category                   amount  note
Cash            2 03/01/2024  Expense  Food & Beverage            128.50  Groceries - Lulu
Cash            3 05/01/2024  Expense  Petrol                      95.00  Petrol, full tank
...
9 transaction(s) in 2 sheet(s) - workbook is valid.
```

Run it after every edit to the workbook. It exits non-zero on the first problem. `examples/broken_workbook.xlsx` is there to try it on: it is missing the `Note` column, so the dry run stops with `error: Sheet 'Cash' missing required columns: Note`.

## Import

```bash
python src/import_transactions.py --workbook data/transactions.xlsx
```

The script prints `wallet-row` for each row as it goes. Expect roughly a second per row plus UI waits, so a 200-row batch takes several minutes.

Set `KEEP_BROWSER_OPEN=1` to leave the browser open afterwards, which is handy when a selector has broken and you want to look at the page.

After the first run on your account, open Money Lover and check two or three entries: the script fills the form and clicks Save, but it does not read the transaction back to confirm it.

## Docker

```bash
docker compose up -d --build
docker compose exec importer python src/import_transactions.py --workbook data/transactions.xlsx
```

The compose file runs a standalone Chromium container and the importer alongside it; `data/`, `chrome-data/` and `src/` are mounted from the repo. Watch the automation live at <http://localhost:7900/?autoconnect=1&resize=scale&password=secret>.

## Configuration

`.env` (loaded by `python-dotenv`):

| Variable | Purpose |
| --- | --- |
| `MONEYLOVER_USER_NAME` | Money Lover login email or username |
| `MONEYLOVER_PASSWORD` | Money Lover password |
| `CHROME_USER_DATA_DIR` | Chrome profile directory, so the session is reused between runs (`./chrome-data` locally) |
| `ENV` | `local` drives Chrome directly; `docker` drives the container at `http://chrome:4444/wd/hub` |
| `KEEP_BROWSER_OPEN` | `1` leaves the browser open after the run |

`.env` and `chrome-data/` are git-ignored. Never commit them: the profile directory holds your logged-in session.

## Limitations

- **Selectors are XPaths against the current web app.** Money Lover changes its markup and the script breaks. All of them live in `src/moneylover_import/selectors.py`, so a fix is one file.
- **No transfers, no receipts, no tags.** Expenses and income only.
- **No duplicate detection.** Running the same workbook twice creates the transactions twice.
- **No verification after save.** It clicks Save and waits a second, then moves on.
- **English UI only**, and the date picker assumes it can navigate year, month and day the way the current UI does.
- **Not resilient to login challenges.** Two-factor auth, a CAPTCHA or a "new device" check will stop it at sign-in.

## Troubleshooting

| Symptom | Cause |
| --- | --- |
| `Workbook not found` | `--workbook` points at a file that does not exist. |
| `Sheet 'X' missing required columns` | Add the missing column; see the workbook format above. |
| `Invalid category` | The name after `Expense\|` is not one of Money Lover's categories. Check the spelling and the capitalisation. |
| `Unsupported date format` | Use `dd/mm/YYYY`, `dd-Mon-YYYY` or `YYYY-mm-dd`, or a real Excel date cell. |
| `Unable to click element` | A selector no longer matches the page. Update `selectors.py`. |
| Stuck on login | Credentials in `.env`, two-factor auth, or a CAPTCHA. |

## Project layout

```
src/moneylover_import/
  cli.py          command line entry point
  importer.py     browser setup, login, the import loop
  schema.py       workbook validation, row parsing, Money Lover categories
  selectors.py    XPath selectors for web.moneylover.me
src/import_transactions.py   thin wrapper so `python src/import_transactions.py` works
tests/            tests for workbook validation and parsing
examples/         a sample workbook and the dry-run script
docs/             images used in this README
```

## Development

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
```

The test suite covers the workbook schema and row parsing, which is the part that can be tested without a browser. The Selenium side has no automated tests; a change there needs a manual run against a real account.

CI runs `ruff check .` and `pytest` on every push and pull request to `master` (`.github/workflows/ci.yml`).

## Contributing

Bug reports with the failing XPath and the page state are the most useful thing you can send. Open an issue before a large pull request, and keep changes to the browser layer small enough to review. Run `ruff check .` and `pytest` before opening a PR.

## License

No license file yet. This project started as a fork of [alamkanak/moneylover-import](https://github.com/alamkanak/moneylover-import) (2023), which was published without a license, and that question is still open here. Until it is settled the code is not offered under an open-source license, so treat it as all rights reserved and open an issue if you want to reuse it.

## Disclaimer

Not affiliated with Money Lover. It automates the web app as you, on your account, so it is your account and your data at stake: run it on a workbook you have checked, and spot-check the result. Automating a third-party site may not be permitted by that site's terms; check them before you rely on this.
