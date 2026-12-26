import pytest
from openpyxl import Workbook
from stand_in import EMAIL, PASSWORD, TOKEN, running

from moneylover_import import cli
from moneylover_import.client import MoneyLoverClient

HEADER = ["Date", "Wallet", "Category", "Amount", "Note"]
TEA = ["24/12/2026", "Cash", "food & beverage", 9.5, "Tea"]
SHOW = ["25/12/2026", "Bank", "Streaming Service", 45, None]
PAY = ["25/12/2026", "Bank", "Salary", 5000, "December"]


@pytest.fixture
def site():
    with running() as stand_in:
        yield stand_in


@pytest.fixture
def run(site, tmp_path, monkeypatch, capsys):
    def go(*rows, answers=(EMAIL, "yes"), password=PASSWORD, options=()):
        book = Workbook()
        for row in [HEADER, *rows]:
            book.active.append(row)
        path = tmp_path / "file.xlsx"
        book.save(path)
        replies = iter(answers)
        monkeypatch.setattr("builtins.input", lambda _: next(replies))
        monkeypatch.setattr(cli, "getpass", lambda _: password)
        client = MoneyLoverClient(f"{site.url}/api", f"{site.url}/token", timeout=5)
        code = cli.main([str(path), *options], client)
        return code, capsys.readouterr().out

    return go


def test_adds_everything_and_checks_it(site, run):
    code, out = run(TEA, SHOW, PAY)
    assert code == 0, out
    assert "Money Lover shows all 3" in out
    assert site.adds[0] == {
        "with": [],
        "account": "w1",
        "category": "food",
        "amount": "9.5",
        "note": "Tea",
        "displayDate": "2026-12-24",
    }
    assert [(a["category"], a["amount"], a["note"]) for a in site.adds[1:]] == [
        ("stream", "45", ""),
        ("pay", "5000", "December"),
    ]
    assert PASSWORD not in out and TOKEN not in out


def test_second_run_adds_nothing(site, run):
    run(TEA, SHOW)
    code, out = run(TEA, SHOW)
    assert (code, len(site.adds)) == (0, 2)
    assert "Nothing new to add" in out


def test_two_equal_purchases_are_both_kept(site, run):
    site.put("w1", "food", 9.5, "2026-12-24", "Tea")
    run(TEA, TEA)
    assert len(site.adds) == 1


def test_warns_when_something_similar_is_already_there(site, run):
    site.put("w1", "out", 9.5, "2026-12-24", "Karak")
    code, out = run(TEA, answers=(EMAIL, "no"))
    assert "same day and amount is already there" in out
    assert (code, site.adds) == (0, [])


def test_check_only_adds_nothing(site, run):
    code, out = run(TEA, answers=(EMAIL,), options=["--check"])
    assert (code, site.adds) == (0, [])
    assert "Nothing was added" in out


def test_names_that_do_not_match_stop_it_before_anything_is_added(site, run):
    code, out = run(
        TEA,
        ["24/12/2026", "Purse", "Salary", 1, ""],
        ["24/12/2026", "Old", "Salary", 1, ""],
        ["24/12/2026", "Cash", "Streaming", 1, ""],
        ["24/12/2026", "Cash", "Other", 1, ""],
        ["24/12/2026", "Cash", "Expense|Salary", 1, ""],
    )
    assert (code, site.adds) == (1, [])
    assert "Your wallets: Cash, Bank" in out
    assert "Did you mean: Streaming Service?" in out
    assert "both an expense and an income" in out
    assert "not an Expense category" in out
    assert out.count("Sheet row") == 5


def test_own_category_in_another_script(site, run):
    run(["24/12/2026", "Cash", "ചായ Tea", 3, "ചായ"])
    assert (site.adds[0]["category"], site.adds[0]["note"]) == ("mine", "ചായ")


def test_wrong_password_then_no_token(site, run):
    code, out = run(TEA, password="wrong-one")
    assert (code, site.adds) == (1, [])
    assert "did not accept" in out and "wrong-one" not in out


def test_password_refused_then_token_from_the_browser(site, run, monkeypatch):
    allow = site.answer
    refuse = lambda path, *rest: (422, "") if path == "/token" else allow(path, *rest)  # noqa: E731
    monkeypatch.setattr(site, "answer", refuse)
    code, out = run(TEA, password=f"AuthJWT {TOKEN}")  # typed at both prompts
    assert (code, len(site.adds)) == (0, 1)
    assert "checks that a person is there" in out and TOKEN not in out


def test_token_instead_of_password(site, run):
    code, _ = run(TEA, answers=("", "yes"), password=f"AuthJWT {TOKEN}")
    assert (code, len(site.adds)) == (0, 1)


def test_website_down(site, run):
    site.down = True
    code, out = run(TEA)
    assert code == 1
    assert "website is down" in out


def test_break_halfway_then_run_again(site, run):
    site.fail_add_number = 2  # saved, but the answer got lost
    code, _ = run(TEA, SHOW, PAY)
    assert (code, len(site.adds)) == (1, 2)
    code, _ = run(TEA, SHOW, PAY)
    assert (code, len(site.saved)) == (0, 3)


def test_stops_after_the_first_when_it_did_not_arrive(site, run):
    site.lose_adds = True
    code, out = run(TEA, SHOW, PAY)
    assert (code, len(site.adds)) == (1, 1)
    assert "does not show these" in out


def test_does_not_follow_a_redirect_with_the_sign_in(site, run, monkeypatch):
    monkeypatch.setattr(site, "answer", lambda *_: (302, ""))
    code, out = run(TEA)
    assert (code, "error 302" in out) == (1, True)


def test_list(site, run):
    code, out = run(answers=(EMAIL,), options=["--list"])
    assert code == 0
    assert "Wallet: Cash" in out and "Income: Other, Salary" in out


def test_first_run_makes_the_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli.os, "startfile", lambda _: None, raising=False)
    assert cli.main([]) == 0
    assert (tmp_path / "data" / "transactions.xlsx").exists()
    assert "Fill it in" in capsys.readouterr().out
