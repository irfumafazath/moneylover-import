# moneylover-import

Selenium-based importer that reads transactions from an Excel workbook and creates them in [Money Lover Web](https://web.moneylover.me/).

## What this tool does

- Opens Money Lover Web and signs in with credentials from `.env`.
- Reads `data/transactions.xlsx`; every sheet name must match an existing wallet name in Money Lover.
- Validates the workbook schema before browser automation starts (required columns + known categories).
- Parses dates (`dd/mm/YYYY`, `dd-Mon-YYYY`, `YYYY-mm-dd`) and amount fields (`Change`, `Withdraw`, `Deposit`).
- Creates each transaction by selecting wallet/category/date, filling amount/note, and saving.
- Uses explicit waits and retries for stale/clickable element issues to reduce flaky failures.
- Fails fast with clear errors when workbook or credentials are missing.

## Input Excel schema

Each sheet contains rows for one wallet.

Required columns:

- `Date`
- `Category` (format `Expense|Category` or `Income|Category`)
- `Note`

Amount columns (at least one must exist):

- `Change` (preferred when present; absolute value is used)
- `Withdraw`
- `Deposit`

Example row:

| Date | Category | Note | Change |
| --- | --- | --- | --- |
| 31/12/2023 | Expense|Bills & Utilities | Electricity bill | -1000 |

> Transfers are not supported by this importer.

## Environment variables

Copy and edit:

```bash
cp .env.example .env
```

Variables:

- `MONEYLOVER_USER_NAME` - login email/username
- `MONEYLOVER_PASSWORD` - login password
- `CHROME_USER_DATA_DIR` - Chrome profile/session path (`./chrome-data` for local)
- `ENV` - `local` or `docker`
- `KEEP_BROWSER_OPEN` - `1` to leave browser open for debugging

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python src/import_transactions.py --workbook data/transactions.xlsx
```

## Run with Docker

```bash
docker compose up -d --build
docker compose exec importer python src/import_transactions.py --workbook data/transactions.xlsx
```

Optional live VNC view of automation:

- http://localhost:7900/?autoconnect=1&resize=scale&password=secret

## Quality checks

```bash
pytest
ruff check .
```

## Troubleshooting

- `Workbook not found`: create `data/transactions.xlsx`.
- `ValidationError`: check required columns and `Category` formatting.
- Login failures: verify credentials and whether MFA/CAPTCHA is enabled.
- UI selector failures: update selectors in `src/moneylover_import/selectors.py`.
