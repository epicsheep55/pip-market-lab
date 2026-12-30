"""Read settled net dollars from two fixed strategies. No ranking or repricing."""
import calendar
import csv
from datetime import date, datetime, timedelta
from decimal import Decimal as D
import hashlib
import io
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "affordable"
FILES = {
    "Accounts.csv": "6eab9454af28a1ca664acbca2efe88099c93dd4845c4224a22a318dbf612fd11",
    "Sales.csv": "61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0",
}
DATES = {"early": ("2024-07-08", "2025-07-25"), "later": ("2025-08-01", "2026-12-28")}
METHODS = ("usual", "rotate")


def inputs(name):
    p = DATA / name
    with p.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == FILES[name]
    with p.open(encoding="ascii", newline="") as f:
        for r in csv.DictReader(f):
            if r["period"] in DATES and r["strategy"] in METHODS and r["micro"] in ("0", "200"):
                yield (r["period"], r["micro"], r["strategy"]), r


def months(period, micro):
    start, end = map(date.fromisoformat, DATES[period])
    table = {}
    while start < end:
        length = calendar.monthrange(start.year, start.month)[1]
        stop = min(end, start.replace(day=length) + timedelta(days=1))
        count = (stop-start).days
        tag = start.strftime("%Y-%m")
        table[tag] = dict(period=period, micro=micro, month=tag, full=int(count == length),
                          days=count, usual_sales=0, rotate_sales=0, usual=D(0), rotate=D(0))
        start = stop
    return table


def group():
    panels = {(p, m): months(p, m) for p in DATES for m in ("0", "200")}
    supplied = list(inputs("Accounts.csv"))
    accounts = dict(supplied)
    assert len(accounts) == len(supplied) == 8
    balances = dict.fromkeys(accounts, D(8))
    last = {}
    lines = 0
    for key, r in inputs("Sales.csv"):
        p, m, strategy = key
        instant = datetime.fromisoformat(r["exit"])
        assert instant.utcoffset() == timedelta(0)
        assert DATES[p][0] <= instant.date().isoformat() < DATES[p][1]
        assert key not in last or last[key] < instant
        last[key] = instant
        month = panels[p, m][instant.strftime("%Y-%m")]
        amount = D(r["net"])
        month[strategy] += amount
        month[strategy + "_sales"] += 1
        balances[key] += amount
        assert balances[key] == D(r["settled"])
        lines += 1
    assert lines == 896
    for key, account in accounts.items():
        period, micro, strategy = key
        rows = list(panels[period, micro].values())
        assert not int(account["missing"]) and not int(account["unresolved"])
        assert balances[key] == D(account["cash"]) == D(8) + D(account["total_net"])
        assert sum(r[strategy+"_sales"] for r in rows) == int(account["sales"])
        assert sum(r[strategy+"_sales"] > 0 for r in rows) == int(account["sale_months"])
        assert sum(r[strategy] > 0 for r in rows) == int(account["positive_months"])
        assert sum(r[strategy] < 0 for r in rows) == int(account["negative_months"])
    result, summary = [], []
    for (p, m), panel in panels.items():
        rows = list(panel.values())
        for r in rows:
            r["delta"] = r["rotate"] - r["usual"]
        result.extend(rows)
        full = [r for r in rows if r["full"]]
        partial = [r for r in rows if not r["full"]]
        both_active = [r for r in full if min(r["usual_sales"], r["rotate_sales"]) > 0]
        diff = sum(r["delta"] for r in rows)
        assert diff == balances[p, m, "rotate"] - balances[p, m, "usual"]
        assert diff == D(accounts[p, m, "rotate"]["delta"])
        out = dict(period=p, micro=m)
        for subset, group_rows in (("full", full), ("partial", partial), ("all", rows)):
            values = [r["delta"] for r in group_rows]
            out[subset + "_months"] = len(group_rows)
            for strategy in METHODS:
                out[subset+"_"+strategy+"_positive"] = sum(r[strategy] > 0 for r in group_rows)
                out[subset+"_"+strategy+"_inactive"] = sum(r[strategy + "_sales"] == 0 for r in group_rows)
            out[subset+"_better"] = sum(x > 0 for x in values)
            out[subset+"_tied"] = sum(x == 0 for x in values)
            out[subset+"_worse"] = sum(x < 0 for x in values)
            out[subset+"_difference"] = sum(values)
            if subset != "partial":
                for label, fn in (("best", max), ("worst", min)):
                    extreme = fn(group_rows, key=lambda r: r["delta"])
                    out[subset+"_"+label] = extreme["month"]
                    out[subset+"_"+label+"_difference"] = extreme["delta"]
                    out[subset+"_without_"+label] = sum(values) - extreme["delta"]
        out["full_both_active"] = len(both_active)
        out["full_better_both_active"] = sum(r["delta"] > 0 for r in both_active)
        summary.append(out)
    return result, summary


def file(name, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = buf.getvalue().encode("ascii")
    path = HERE / name
    if sys.argv[1:] == ["--record"]:
        with path.open("xb") as handle:
            handle.write(data)
    assert path.read_bytes() == data
    print(name, len(rows), "rows verified")


def independent(rows, summaries):
    other = HERE.parent / "critic" / "round5"
    with (other / "Months.csv").open(encoding="ascii", newline="") as f:
        for source, copy in zip(rows, csv.DictReader(f), strict=True):
            for field, val in source.items():
                if field in ("period", "month", "micro"):
                    assert val == copy[field]
                else:
                    assert val == D(copy[field])
    with (other / "Summary.csv").open(encoding="ascii", newline="") as f:
        audit = {(r["period"], r["micro"], r["scope"]): r for r in csv.DictReader(f)}
    assert len(audit) == 16
    for row in summaries:
        for scope in ("all", "full", "partial"):
            p, m = row["period"], row["micro"]
            ref = audit[p, m, scope]
            columns = dict(months="months", usual_positive="usual_positive",
                           rotate_positive="rotate_positive", usual_inactive="usual_inactive",
                           rotate_inactive="rotate_inactive", better="beats",
                           tied="ties", worse="loses", difference="delta")
            if scope != "partial":
                assert row[scope+"_best"] == ref["best_month"]
                columns.update(best_difference="best_delta", without_best="delta_without_best")
            for field, their_field in columns.items():
                assert row[scope+"_"+field] == D(ref[their_field])
        assert row["full_both_active"] == row["full_months"] - int(audit[p,m,"any_inactive"]["months"])
        assert row["full_better_both_active"] == row["full_better"] - int(audit[p,m,"any_inactive"]["beats"])
    print("All 60 pairs and 12 scope summaries agree with the independent reader")


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled.")
    rows, summary = group()
    file("Monthly.csv", rows)
    file("Comparison.csv", summary)
    if sys.argv[1:] != ["--record"]:
        independent(rows, summary)
