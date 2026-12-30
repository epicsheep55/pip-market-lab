"""Read-only replay, edge cases and receipt check. Use --receipt once."""
import csv
import io
import json
import sys
from collections import defaultdict
from decimal import Decimal as D, InvalidOperation
from pathlib import Path

P = Path(__file__).resolve().parent
sys.path.insert(0, str(P))
import study as s
import seal


def reject(label, func):
    try:
        func()
    except (KeyError, ValueError, InvalidOperation):
        return label
    raise AssertionError("Accepted "+label)


def faults():
    tested = []
    data = seal.names[2:]
    inputs = {f: s.read(f) for f in data}
    checks = [(s.M+"Factors.csv", s.prior, "price_factor"), (s.M+"Yields.csv", s.prior, "yield_on_entry"),
              (s.M+"cash_dates/Action.csv", s.prior, "split_factor"), (s.A+"Funds.csv", s.recent, "WDC_units"),
              (s.C+"Marks.csv", s.recent, "close"), (s.C+"crosscheck/Marks.csv", s.recent, "close"),
              (s.C+"capital/Events.csv", s.recent, "amount")]
    for name, reader, field in checks:
        rows = inputs[name]
        for action, changed in [("missing", rows[1:]), ("duplicate", rows+[rows[0]]),
                                ("zero "+field, [{**rows[0], field: "0"}]+rows[1:])]:
            loaded = {**inputs, name: changed}
            tested.append(reject(action+" "+name, lambda: reader(loaded.__getitem__)))
    name = s.C+"capital/Events.csv"
    edited = [{**r, "split":"1"} if r["ticker"] == "SNDK" else r for r in inputs[name]]
    tested.append(reject("Sandisk split dropped", lambda: s.recent({**inputs, name: edited}.__getitem__)))
    # Remove every one of the 426 observations in turn, including opening and exit dates.
    count = 0
    for b in [*s.prior().values(), s.recent()]:
        for key in list(b.factor):
            original = b.factor.pop(key)
            reject(str(key), lambda: s.simulate(b, len(b.dates)-1, "standard", "half", {}))
            count += 1
            b.factor[key] = original
    assert count == 426
    return tested, count


def synthetic():
    dates = s.NEW_DATES[:5]
    tickers = ("A", "B", "C")
    def run(factors, income=(), low_ticket=False):
        f = {(d, t): D(x) for d, x in zip(dates, (1, *factors), strict=True) for t in tickers}
        if low_ticket:
            f[dates[2], "B"] = D(".003")
        b = s.Basket(dates, tickers, f, list(income), [], "")
        return s.simulate(b, 4, "standard", "half", {})
    for factors, status in [((1,1,1,1),"never"), ((1,1,1,3),"last_mark"),
                             ((1,1,3,1),"next_is_final")]:
        m, tickets, actual = run(factors)
        assert status == actual and len(tickets) == 3 and all(t["event"] == "final" for t in tickets)
    a, t, result = run((3,1,4,4))
    assert result == "sold" and a[0]["first_hit"] and len(t) == 6 and a[1]["sale_due"] < s.CAP
    assert a[1]["locked"] == 0 and a[1]["sale_due"] == a[2]["locked"] == a[3]["locked"]
    assert not a[1]["settled_cash"] and a[2]["settled_cash"] == a[2]["locked"]
    assert sum(r["first_hit"] for r in a) == 1 and sum(r["event"] == "half" for r in a) == 1
    assert all(r["original_fraction_sold"] == D(".5") for r in t)
    # A signal one tiny fraction of a cent above the threshold, then flat prices.
    rate = s.RATE["standard"]
    unit = s.opening(s.CAP, rate)
    flat = (D(80003)+D("1e-30"))/(3*unit*(1-rate))
    rows, orders, status = run((flat,)*4)
    assert status == "sold" and s.cents(rows[0]["net"]) == 80000
    assert s.cents(rows[1]["sale_due"]) == D("39998.50")
    assert s.cents(rows[-1]["net"]) == D("79997")
    assert run((3,3,3,3), low_ticket=True)[2] == "below_minimum"
    div = D(".01")
    income = [(dates[2], dates[3], "A", div), (dates[3], dates[4], "B", div)]
    m, t, status = run((3,3,3,3), income)
    assert m[1]["pending_dividends"] == unit*div and m[1]["paid_dividends"] == 0
    assert m[2]["incoming_dividends"] == unit*div and m[2]["pending_dividends"] == unit*div/2
    assert m[3]["incoming_dividends"] == unit*div/2 and m[3]["pending_dividends"] == 0
    return ["no signal", "final hit", "next close final", "reversal with shortfall",
            "one sale only", "settlement lag", "flat prices at threshold", "minimum abort",
            "sale-day ex-date retained", "reduced later ex-date", "payment-date credit"]


def reconcile(raw):
    def rows(key):
        return list(csv.DictReader(io.StringIO(raw[key].decode())))
    months, tickets, cases = rows("Months.csv"), rows("Sales.csv"), rows("Summary.csv")
    assert (len(months), len(tickets), len(cases)) == (964,258,42)
    groups = defaultdict(list)
    for r in months:
        groups[tuple(r[k] for k in ("year","horizon","cost","policy"))].append(r)
    assert len(groups) == 84
    for (y, h, c, policy), group in groups.items():
        assert len(group) == int(h)
        prev = s.CAP
        for r in group:
            settled = D(r["locked"])+D(r["paid_dividends"])
            assert abs(settled-D(r["settled_cash"])) < D("2e-9")
            value = settled+D(r["sale_due"])+D(r["open_gross"])-D(r["fee_if_exit"])
            assert abs(value-D(r["net"])) < D("4e-9")
            assert abs(D(r["net"])-prev-D(r["change"])) < D("2e-9")
            prev = D(r["net"])
        assert group[-1]["event"] == "final" and not D(group[-1]["open_gross"])
        if int(h) == 12:
            paired = groups[y, "11", c, policy]
            assert all(x["net"] == z["net"] for x,z in zip(group[:11], paired, strict=True))
    signal = {(r["year"], r["first_hit"], r["half_sale"]) for r in cases if r["first_hit"]}
    assert signal == {("2026", "2026-04-30", "2026-05-29")}
    for r in cases:
        if r["year"] != "2026":
            assert r["half_end"] == r["hold_end"]
        else:
            assert D(r["net_receipt"]) > s.CAP
            assert D(r["half_june"]) < D(r["hold_june"]) and D(r["half_end"]) > D(r["hold_end"])
    return dict(account_ledgers=len(groups), monthly_rows=len(months), ticket_rows=len(tickets),
                unique_starts=len({r["year"] for r in cases}), unique_activations=len(signal),
                distinct_entry_and_month_observations=426, unpriced_required_marks=0, real_orders=0)


def main():
    raw = s.build()
    for name, data in raw.items():
        assert (P/name).read_bytes() == data, name
    tested, removed = faults()
    report = dict(python="3.12", ledger=reconcile(raw), missing_price_rejections=removed,
                  malformed_inputs_rejected=tested, synthetic_checks=synthetic())
    report["files"] = {n:seal.digest(n) for n in ["Freeze.json","ScoreLock.json","verify.py",*raw]}
    encoded = (json.dumps(report, indent=2)+"\n").encode()
    if sys.argv[1:] == ["--receipt"]:
        with (P/"Receipt.json").open("xb") as f:
            f.write(encoded)
    assert (P/"Receipt.json").read_bytes() == encoded
    print(report["ledger"], len(tested), "malformed inputs rejected,",
          len(report["synthetic_checks"]), "synthetic controls passed")


if __name__ == "__main__":
    main()
