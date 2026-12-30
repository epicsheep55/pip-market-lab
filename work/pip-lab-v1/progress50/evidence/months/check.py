"""29 Dec 2026. Describe two published $8 ledgers without changing a trade.
Each UTC day-end closes a trailing 30-day window. Count gains strictly above
zero by exit date. Keep partial prefixes and partial calendar months separate.
Missing prices or gaps suppress this report. Run with Python 3.12 -B.
"""
import csv
import hashlib
import io
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
here = Path(__file__).resolve().parent
lab = here.parents[2]
prior = lab / "teams/quantity_hold"
margin = lab / "runs/brief29/margin"
start, stop = date(2025, 8, 1), date(2026, 12, 28)
days = [start + timedelta(i) for i in range((stop - start).days)]


def read_pin(path, pin):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == pin
    return json.loads(data)


def original(filename):
    with (prior / filename).open(encoding="ascii", newline="") as f:
        return [row for row in csv.DictReader(f) if row["case"] == "all/10/lot"]


summary = read_pin(margin / "Summary.json", "7e280940147d4a9eb04e93465fb05ef018fd767c2675f8f671aab4ddaa2e578a")
logs = read_pin(margin / "Lots.json", summary["log"])
old = original("Monthly.csv")
reviews = original("Reviews.csv")
assert [r["decision_utc"] for r in reviews] == [f"{d}T{hour:02}:00Z" for d in days for hour in range(0, 24, 6)]
assert [r["decision_utc"] for r in reviews if r["disposition"] == "sale"] == [t[0] for t in logs["0"]["active"]]
with (prior / "Accounts.csv").open(encoding="ascii") as f:
    account, = [r for r in csv.DictReader(f) if (r["window"], r["adverse_bp"], r["kind"]) == ("all", "10", "lot")]
assert not account["unresolved"] and all(account[k] == "0" for k in ("missed_history", "missed_entry", "missing_marks"))


def ledger(rows, totals):
    assert len(rows) == totals["sales"] == 266
    assert sum(totals["skipped"].values()) + len(rows) == len(reviews)
    assert not totals["skipped"].get("missing_entry")
    daily = defaultdict(lambda: [0, D(0), D(0), D(0)])  # sales, realized, cash change, change in open cost
    balance = D(8)
    last = ""
    for decision, _, entry, exit_at, _, _, _, _, debit, credit, gain, settled in rows:
        assert exit_at and credit and last < decision < entry <= exit_at
        buy, sell = date.fromisoformat(entry[:10]), date.fromisoformat(exit_at[:10])
        assert start <= buy <= sell < stop and D(credit) - D(debit) == D(gain)
        balance += D(gain)
        assert balance == D(settled)
        daily[buy][2] -= D(debit)
        daily[buy][3] += D(debit)
        daily[sell][0] += 1
        daily[sell][1] += D(gain)
        daily[sell][2] += D(credit)
        daily[sell][3] -= D(debit)
        last = exit_at
    assert balance == D(totals["cash"])
    return daily


def report(fee):
    totals, rows = summary["costs"][fee], logs[fee]["active"]
    daily = ledger(rows, totals)
    cash, open_cost = D(8), D(0)
    cumulative = [cash]
    by_month = defaultdict(list)
    for i, day in enumerate(days, 1):
        sales, gain, change, inc = daily[day]
        cash += change
        open_cost += inc
        assert 0 <= open_cost <= D(".62") and cash + open_cost == cumulative[-1] + gain
        cumulative.append(cash + open_cost)
        trailing = sum(daily[d][1] for d in days[max(0, i-30):i])
        assert trailing == cumulative[i] - cumulative[max(0, i-30)]
        by_month[str(day)[:7]].append((sales, gain, cash, open_cost, trailing if i >= 30 else None))
    assert open_cost == 0 and cash == D(totals["cash"])
    assert list(by_month) == [r["month"] for r in old]
    for r in old:
        m = r["month"]
        bucket = by_month[m]
        sales, net = sum(x[0] for x in bucket), sum(x[1] for x in bucket)
        cash, open_cost = bucket[-1][2:4]
        if fee == "0":
            assert r["frozen"] == "0" and sales == int(r["sales"])
            assert (net, cash, open_cost) == tuple(D(r[k]) for k in ("closed_net", "cash_remaining", "unsettled_debit"))
        full = [x[4] for x in bucket if x[4] is not None]
        yield dict(added_usd_per_side=D(fee)/1000000, month_utc=m, days=len(bucket),
                   partial_calendar=int(m == "2026-12"), sales=sales, realized_usd=net, cash_usd=cash,
                   open_debit_usd=open_cost, partial_prefixes=len(bucket)-len(full), complete_30d=len(full),
                   gain_30d=sum(x > 0 for x in full), loss_30d=sum(x < 0 for x in full),
                   worst_30d=min(full), best_30d=max(full), latest_30d=full[-1])


def verify_rolling(case):
    # Independently filter raw sales by both endpoints, without day buckets.
    rows = original("Sales.csv")
    sales = [(date.fromisoformat(t["exit_utc"][:10]), D(t["credit"]) - D(t["debit"])) for t in rows]
    assert len(sales) == 266
    windows = [(end, sum(n for d, n in sales if begin <= d <= end))
               for begin, end in zip(days[:-29], days[29:], strict=True)]
    fields = ("complete_30d", "gain_30d", "loss_30d", "worst_30d", "best_30d", "latest_30d")
    for r in case:
        values = [n for d, n in windows if str(d)[:7] == r["month_utc"]]
        assert [r[k] for k in fields] == [
            len(values), sum(n > 0 for n in values), sum(n < 0 for n in values),
            min(values), max(values), values[-1]]
    last = max(d for d, net in windows if net >= 0)
    print("Base rolling fields verified", len(case)*len(fields), "last nonloss", last,
          "consecutive negative windows through Dec 27", (days[-1]-last).days)


def main():
    rows = []
    for fee in ("0", "200"):
        case = list(report(fee))
        if fee == "0":
            verify_rolling(case)
        rows.extend(case)
        complete = case[:-1]
        print("Added millionths per side", fee, "full months gaining", sum(r["realized_usd"] > 0 for r in complete),
              "worst month", min((r["realized_usd"], r["month_utc"]) for r in complete))
        print("Months 1-12, 13-16, Dec 1-27", *(sum(r["realized_usd"] for r in span)
              for span in (case[:12], case[12:16], case[16:])))
        print("Partial / full / positive / negative windows", *(sum(r[k] for r in case)
              for k in ("partial_prefixes", "complete_30d", "gain_30d", "loss_30d")))
        print("Last trailing net", case[-1]["latest_30d"], "ending cash", case[-1]["cash_usd"])
    bad = logs["0"]["active"]
    for invalid in (bad[:-1], [bad[0][:9] + [None] + bad[0][10:]] + bad[1:]):
        try:
            ledger(invalid, summary["costs"]["0"])
        except AssertionError:
            continue
        raise AssertionError("Missing sale or credit did not suppress the ledger")
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    dest = here / "Months.csv"
    if sys.argv[1:] == ["--save"]:
        with dest.open("xb") as f:
            f.write(out.getvalue().encode("ascii"))
    assert dest.read_bytes() == out.getvalue().encode("ascii")


if __name__ == "__main__":
    main()
