# moneylover-import

Adds expenses and income from an Excel file to your [Money Lover](https://web.moneylover.me/) account.
Money Lover has no import of its own, so this tool sends each row the way its website does.

It runs on a computer, not on a phone. It needs Money Lover's website to be working: if
[web.moneylover.me](https://web.moneylover.me/) does not load in your browser, this tool cannot work either.

## Who it is for

People who already track spending in Money Lover and have their transactions somewhere else: a bank statement
in a spreadsheet, a card export, or old months to catch up on. It is not a sync tool.

## Use it on Windows

1. Install [Python](https://www.python.org/downloads/) 3.9 or newer, once.
2. On this page press **Code**, then **Download ZIP**, and extract the ZIP.
3. Double-click **Import to Money Lover.bat**. The first time, it makes an empty Excel file and opens it.
4. Fill the file in, save it, and close Excel.
5. Double-click **Import to Money Lover.bat** again and sign in. It shows what it will add and waits for your yes.

You can also drop any other Excel file on **Import to Money Lover.bat**.

## The Excel file

| Date | Wallet | Category | Amount | Note |
| --- | --- | --- | --- | --- |
| 24/12/2026 | Cash | Food & Beverage | 9.50 | Tea |
| 25/12/2026 | Bank | Salary | 5000 | December |

The columns Date, Category, Note and Amount have to exist. A note may be empty.

- **Date:** a normal Excel date, or text like `31/12/2026`, `31-Dec-2026` or `2026-12-31`.
- **Wallet** and **Category:** the names as you see them in Money Lover, your own ones included.
  With no Wallet column, the sheet's name is used as the wallet.
- **Amount:** a plain number. The category decides whether it is an expense or income.
- If the same category name is used for both, write `Expense|Other` or `Income|Other`.
- The older columns `Change`, `Withdraw` and `Deposit` still work in place of `Amount`.

Transfers between wallets, receipt images and tags are not supported.

## What it does to keep your records right

- It checks every row and every name first, and adds nothing if one is wrong.
- It leaves out rows that are already in Money Lover, so you can run the same file twice.
- It marks a row when something with the same day and amount is already in that wallet.
- After sending, it reads the transactions back and tells you if one is missing.

## Your sign-in

You type your email and password each time. They go only to Money Lover over a secure
connection, and are not saved or printed. Files in the `data` folder stay out of Git.

Money Lover's Log In page has a robot check (reCAPTCHA), so it may refuse a password typed into this tool.
If it does, or if you sign in with Google or Apple, use your browser's sign-in instead:

1. In Chrome or Edge on the computer, sign in at web.moneylover.me.
2. Press F12, open **Network**, then press F5 to reload the page.
3. Click the request named `info` or `list`. Under **Request Headers**, find **Authorization**
   and copy the long text after the word `AuthJWT`.
4. At the tool's email question press Enter, and paste it.

Treat that text like a password, and never send it to anyone.

## Check a file without signing in

```bash
python examples/check_workbook.py examples/sample_workbook.xlsx
```

It prints the rows, or every problem it finds. `examples/broken_workbook.xlsx` is missing the `Note` column,
so you can see what an error looks like. Nothing is sent to Money Lover.

![The sample workbook](docs/workbook.png)

*The sample workbook uses one sheet for each wallet and the older amount columns.*

## For developers

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python src/import_transactions.py --check my.xlsx   # show, add nothing
python src/import_transactions.py --list            # wallets and categories
pytest
ruff check .
```

The tests use a stand-in for Money Lover on your own computer (`tests/stand_in.py`).
Money Lover does not document its web service, so a change on its side can break this tool.
The requests are all in `src/moneylover_import/client.py`.

`pip install -e .` also gives you a `moneylover-import` command.

## Project layout

```
src/moneylover_import/
  cli.py          what you see on the screen
  workbook.py     reads and checks the Excel file
  importer.py     matches names, leaves out duplicates, adds the rest
  client.py       the requests to Money Lover
examples/         sample workbooks and the check script
tests/            tests, with a stand-in for Money Lover
```

CI runs `ruff check .` and `pytest` on every push and pull request to `master`.

## Contributing

Open an issue before a large pull request. Run `ruff check .` and `pytest` before opening one.
Never put your password, or the sign-in text from your browser, in an issue.

## License

No license file yet. This project started as a fork of [alamkanak/moneylover-import](https://github.com/alamkanak/moneylover-import) (2023), which was published without a license, and that question is still open here. Until it is settled the code is not offered under an open-source license, so treat it as all rights reserved and open an issue if you want to reuse it.

## Disclaimer

Not affiliated with Money Lover. It sends requests to Money Lover's web service as you, on your account, so it is your account and your data at stake: run it on a workbook you have checked, and spot-check the result. Automating a third-party site may not be permitted by that site's terms; check them before you rely on this.
