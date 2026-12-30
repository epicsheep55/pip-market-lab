"""Read only the two published affordable ledgers, aggregate existing exits by UTC month."""
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal, getcontext
from fractions import Fraction
from hashlib import file_digest
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "affordable"
FINGERPRINT = {
    "Accounts.csv": "6eab9454af28a1ca664acbca2efe88099c93dd4845c4224a22a318dbf612fd11",
    "Sales.csv": "61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0",
}
RANGES = {"early": (date(2024,7,8), date(2025,7,25)),
          "later": (date(2025,8,1), date(2026,12,28))}
LABELS = ("usual", "rotate")
MICRO = ("0", "200")
getcontext().prec = 60


def selected(name):
    file = SOURCE / name
    with file.open("rb") as stream:
        assert file_digest(stream,"sha256").hexdigest() == FINGERPRINT[name]
    with file.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            p,m,s = row["period"], row["micro"], row["strategy"]
            if p in RANGES and m in MICRO and s in LABELS:
                yield (p,m,s), row


def windows(period):
    current, end = RANGES[period]
    while current < end:
        boundary = date(current.year + int(current.month == 12), current.month % 12 + 1, 1)
        right = min(boundary, end)
        yield current.isoformat()[:7], int(current.day == 1 and right == boundary), current, right
        current = right


def money(number):
    whole = number * 10**12
    assert whole.denominator == 1
    units, fraction = divmod(abs(whole.numerator), 10**12)
    return ("-" if number < 0 else "") + f"{units}.{fraction:012d}"


def save(name, rows):
    file = HERE / name
    buf = StringIO(newline="")
    writer = csv.DictWriter(buf,fieldnames=rows[0],lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = buf.getvalue().encode("utf-8")
    if not file.exists():
        with file.open("xb") as stream:
            stream.write(payload)
    assert file.read_bytes() == payload


def summary(period, micro, scope, rows):
    out = dict(period=period, micro=micro, scope=scope, months=len(rows))
    for name in LABELS:
        values = [r[name] for r in rows if r[name+"_sales"]]
        out[name+"_positive"] = sum(v>0 for v in values)
        out[name+"_negative"] = sum(v<0 for v in values)
        out[name+"_flat_active"] = sum(v==0 for v in values)
        out[name+"_inactive"] = len(rows)-len(values)
        out[name+"_net"] = money(sum(values))
    out["beats"] = sum(r["delta"] > 0 for r in rows)
    out["ties"] = sum(r["delta"] == 0 for r in rows)
    out["loses"] = sum(r["delta"] < 0 for r in rows)
    assert out["beats"]+out["ties"]+out["loses"] == len(rows)
    total = sum(r["delta"] for r in rows)
    assert total == Fraction(out["rotate_net"]) - Fraction(out["usual_net"])
    out["delta"] = money(total)
    if scope in ("all","full"):
        best = max(rows, key=lambda r:r["delta"])
        residual = sum(r["delta"] for r in rows if r["month"] != best["month"])
        assert residual == total-best["delta"]
        out.update(best_month=best["month"], best_delta=money(best["delta"]),
                   delta_without_best=money(residual))
    return out


def run():
    accounts, ledger = {}, defaultdict(list)
    by_month = Counter()
    for key,row in selected("Accounts.csv"):
        assert key not in accounts and row["missing"] == row["unresolved"] == "0"
        accounts[key] = row
    for key,row in selected("Sales.csv"):
        stamp = datetime.fromisoformat(row["exit"])
        assert stamp.tzinfo == UTC and stamp.strftime("%Y-%m-%dT%H:00Z") == row["exit"]
        a,b = RANGES[key[0]]
        assert a <= stamp.date() < b and (not ledger[key] or ledger[key][-1][0]<stamp)
        ledger[key].append((stamp, Decimal(row["net"])))
        by_month[key,row["exit"][:7]] += Fraction(row["net"])
    assert len(accounts) == len(ledger) == 8 and accounts.keys() == ledger.keys()
    monthly, summaries = [], []
    for period in RANGES:
        for micro in MICRO:
            subset = []
            for month,full,left,right in windows(period):
                record = dict(period=period,micro=micro,month=month,full=full)
                counts = {}
                for strategy in LABELS:
                    key = (period,micro,strategy)
                    # Independent check with date intervals and decimal addition.
                    entries = [v for instant,v in ledger[key] if left <= instant.date() < right]
                    record[strategy] = by_month[key,month]
                    assert record[strategy] == sum(entries,Decimal(0))
                    counts[strategy+"_sales"] = len(entries)
                record["delta"] = record["rotate"]-record["usual"]
                record.update(counts,days=(right-left).days)
                subset.append(record)
            for strategy in LABELS:
                key = (period,micro,strategy)
                acc = accounts[key]
                assert int(acc["sales"]) == sum(r[strategy+"_sales"] for r in subset)
                assert int(acc["sale_months"]) == sum(r[strategy+"_sales"]>0 for r in subset)
                assert int(acc["positive_months"]) == sum(r[strategy]>0 for r in subset)
                assert int(acc["negative_months"]) == sum(r[strategy]<0 for r in subset)
                assert Fraction(acc["total_net"]) == sum(r[strategy] for r in subset)
            assert sum(r["delta"] for r in subset) == Fraction(accounts[period,micro,"rotate"]["delta"])
            monthly.extend(subset)
            for scope,group in (("all",subset),("full",[r for r in subset if r["full"]]),
                                ("partial",[r for r in subset if not r["full"]]),
                                ("any_inactive",[r for r in subset if not (r["usual_sales"] and r["rotate_sales"])])):
                summaries.append(summary(period,micro,scope,group))
    assert len(monthly) == len({(r["period"],r["micro"],r["month"]) for r in monthly}) == 60
    for row in monthly:
        for key in (*LABELS, "delta"):
            row[key] = money(row[key])
    save("Months.csv",monthly)
    save("Summary.csv",summaries)
    print(len(accounts),"accounts,",sum(map(len,ledger.values())),"recorded sales,",
          len(monthly),"paired months. All balances of monthly net differences reconcile.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    run()
