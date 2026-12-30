"""Synthetic review and settlement fixtures only."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path


module = run_path(str(Path(__file__).with_name("months.py")))
attribute = module["attribute"]


def clock(window, picks):
    left, end = module["bounds"](window)
    while left < end:
        stamp = left.strftime("%Y-%m-%dT%H:%MZ")
        status = picks.get(stamp, "blank")
        yield dict(decision=stamp, symbol="AAA" if status != "blank" else "", status=status)
        left += 6 * module["HOUR"]


if __name__ == "__main__":
    empty = dict(unresolved="0", missing="0", sales="0", cash="8", refused_close="0", refused_open="0")
    _, totals = attribute("full", empty, clock("full", {}), [])
    assert totals["no_signals"] == totals["no_sales"] == totals["fully_idle"] == 16
    assert totals["days"] == 487 and totals["reviews"] == 1948 and totals["partial_months"] == 0
    account = dict(empty, sales="1", cash="7.94", refused_close="1", refused_open="1")
    picks = {"2026-08-31T18:00Z": "bought", "2026-10-01T00:00Z": "close", "2026-10-01T06:00Z": "open"}
    reviews = list(clock("restart", picks))
    lot = dict(symbol="AAA", decision="2026-08-31T18:00Z", entry="2026-08-31T19:00Z",
               exit="2026-09-01T00:00Z", debit="0.60", credit="0.54", net="-0.06", settled="7.94")
    months, totals = attribute("restart", account, reviews, [lot])
    assert totals["days"] == 122 and totals["reviews"] == 488 and totals["months"] == 4
    assert totals["no_signals_months"] == "2026-09 2026-11"
    assert totals["no_sales_months"] == "2026-08 2026-10 2026-11"
    assert totals["fully_idle_months"] == "2026-10 2026-11"
    assert totals["active_no_sales_months"] == "2026-08"
    assert totals["active_loss_months"] == "2026-09" and totals["active_loss_usd"] == D("-.06")
    assert months["2026-08"]["debit_out"] == months["2026-09"]["debit_in"] == D(".60")
    assert months["2026-10"]["signals"] == 2 and months["2026-10"]["buys"] == 0
    assert months["2026-08"]["cash_end"] == D("7.40") and months["2026-09"]["cash_end"] == D("7.94")
    for case, schedule, record in (
        (dict(account, missing="1"), reviews, lot), (dict(account, unresolved="1"), reviews, lot),
        (dict(account, refused_close="0"), reviews, lot), (account, reviews[:-1], lot),
        (account, reviews[::-1], lot), (account, reviews, dict(lot, net="0.02")),
        (account, reviews, dict(lot, symbol="BBB")), (dict(account, outstanding_debit="0.6"), reviews, lot),
    ):
        try:
            attribute("restart", case, schedule, [record])
        except ValueError:
            continue
        raise AssertionError("invalid synthetic fixture passed")
    print("11 synthetic checks and 8 invalid records passed")
