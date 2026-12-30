"""Synthetic ledger checks only. No provider, trial or control records."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("months.py")))
hour, utc = api["hour"], api["utc"]


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%MZ")


def lot(d, reason, delay, net):
    return dict(decision=d, symbol="AAA", entry=stamp(utc(d)+hour), exit=stamp(utc(d)+delay*hour),
                reason=reason, debit="0.60", credit=str(D(".60")+D(net)), net=net, gross=net,
                units="1", buy=".60", sell=str(D(".60")+D(net)), cap=".62")


def fixture(window, lots, busy):
    start, stop = api["lib"]["bounds"](window)
    statuses = {r["decision"]: "bought" for r in lots}
    statuses.update({d: "busy" for d in busy})
    reviews = []
    while start < stop:
        d = stamp(start)
        reviews.append(dict(decision=d, symbol="AAA" if d in statuses else "", status=statuses.get(d, "blank")))
        start += 6 * hour
    cash = D(8)
    for r in lots:
        cash += D(r["net"])
        r["settled"] = str(cash)
    account = dict(cash=str(cash), sales=str(len(lots)), missing="0", unresolved="0",
                   refused_close="0", refused_open="0")
    months, totals = api["calendar"]((window, "fake", "0"), account, reviews, lots, True)
    return reviews, months, totals


if __name__ == "__main__":
    carried = lot("2026-07-31T18:00Z", "early", 8, "-.06")
    day = lot("2026-08-01T00:00Z", "time", 25, ".05")
    early = lot("2026-08-31T18:00Z", "early", 8, "-.02")
    stop = lot("2026-10-01T00:00Z", "stop", 1, "-.09")
    a, b = [carried, early, stop], [day, early.copy(), stop.copy()]
    first, full, ft = fixture("full", a, [day["decision"]])
    second, restart, rt = fixture("restart", b, [])
    pair, changes = api["compare"]("new", "fake", "0", first, second, a, b)
    assert full["2026-07"]["debit_out"] == full["2026-08"]["debit_in"] == D(".60")
    assert full["2026-08"]["debit_out"] == full["2026-09"]["debit_in"] == D(".60")
    assert full["2026-08"]["net"] == D("-.06") and restart["2026-08"]["net"] == D(".05")
    assert ft["early"] == 2 and rt["early"] == rt["time"] == rt["stop"] == 1
    assert full["2026-11"]["fully_idle"] == 1
    assert pair["identical"] == 2 and pair["restart_only"] == 1 and pair["full_only"] == 0
    assert pair["restart_minus_full"] == D(".11") and pair["carry_in_debit"] == D(".60")
    assert [r["difference"] for r in changes] == ["carry_in", "restart_only"]
    api["check_clock"](lot("2026-08-31T18:00Z", "stop", 7, "-.09"), True)
    for invalid, permitted in (
        (early, False), (dict(early, exit="2026-09-01T01:00Z"), True),
        (dict(early, exit="2026-09-01T03:00Z"), True), (dict(day, reason="stop"), True),
        (dict(early, reason="time"), True), (dict(stop, reason="other"), True),
        (lot("2026-11-30T00:00Z", "early", 8, "-.02"), True),
    ):
        try:
            api["check_clock"](invalid, permitted)
        except ValueError:
            continue
        raise AssertionError("invalid exit passed")
    print("8 synthetic calendar and overlap checks, a waiting-hour stop and 7 invalid exit tests passed")
