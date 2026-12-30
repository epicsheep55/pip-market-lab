"""Synthetic records only. This never opens a study ledger."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path


module = run_path(str(Path(__file__).with_name("monthly.py")))
attribute = module["attribute"]


def synthetic():
    account = dict(missing="0", unresolved="0", sales="2", cash="8.02")
    first = dict(symbol="A", decision="2026-08-31T18:00Z", entry="2026-08-31T19:00Z",
                 exit="2026-09-01T00:00Z", debit="0.60", credit="0.66", net="0.06", settled="8.06")
    last = dict(symbol="B", decision="2026-11-28T00:00Z", entry="2026-11-28T01:00Z",
                exit="2026-11-29T01:00Z", debit="0.55", credit="0.51", net="-0.04", settled="8.02")
    trades = [first, last]
    periods, totals, carries = attribute("restart", account, trades)
    assert len(periods) == 4 and totals["no_sales"] == 2
    assert periods["2026-08"]["net"] == 0 and periods["2026-08"]["cash_end"] == D("7.40")
    assert periods["2026-08"]["open_debit_end"] == periods["2026-09"]["open_debit_start"] == D("0.60")
    assert periods["2026-09"]["net"] == D("0.06") and periods["2026-09"]["cash_end"] == D("8.06")
    assert periods["2026-10"]["sales"] == periods["2026-10"]["buys"] == 0
    assert totals["net"] == D("0.02") and len(carries) == 1
    empty = dict(account, sales="0", cash="8")
    full, zero, _ = attribute("full", empty, [])
    assert len(full) == zero["no_sales"] == 16 and zero["net"] == 0
    assert list(full)[-4:] == list(periods)
    for invalid, rows in ((dict(account, missing="1"), trades), (dict(account, unresolved="1"), trades),
                          (dict(account, outstanding_debit="0.60"), trades), (account, trades[::-1]),
                          (account, [first, dict(last, net="-0.05")]), (dict(account, cash="8.01"), trades)):
        try:
            attribute("restart", invalid, rows)
        except ValueError:
            continue
        raise AssertionError("invalid synthetic records accepted")
    print("8 synthetic checks and 6 rejection cases passed")


if __name__ == "__main__":
    synthetic()
