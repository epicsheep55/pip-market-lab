"""Group only recorded omit_jump sales by settlement month. Python 3.12 -B."""
import calendar
from collections import Counter
from datetime import date, datetime, timedelta, UTC
from fractions import Fraction
from hashlib import file_digest
from io import StringIO
from pathlib import Path
import csv
import json

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
RULE = "robustness/omit_jump"
WINDOWS = {
    "all": (BASE, "2025-08-01", "2026-12-27",
            "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925"),
    "early": (BASE / "transfer", "2024-07-08", "2025-07-24",
              "b0b6ecceba31fa2cdeefca60629721338690fbbcb1b4e845b187c2ccb8040f8a"),
}
UNIT = 10**12
START = 8 * UNIT


def ticks(raw):
    value = Fraction(raw) * UNIT
    assert value.denominator == 1
    return value.numerator


def dollars(value):
    whole, fraction = divmod(abs(value), UNIT)
    return ("-" if value < 0 else "") + f"{whole}.{fraction:012d}"


def stamp(text):
    instant = datetime.fromisoformat(text)
    assert instant.tzinfo == UTC and instant.strftime("%Y-%m-%dT%H:00Z") == text
    return instant


def calendar_days(start, end):
    days = Counter()
    for n in range(1 + (end-start).days):
        current = start + timedelta(days=n)
        days[current.strftime("%Y-%m")] += 1
    return days


def write_checked(name, rows):
    buf = StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = buf.getvalue().encode("utf-8")
    file = HERE / name
    if not file.exists():
        with file.open("xb") as stream:
            stream.write(content)
    assert file.read_bytes() == content


def audit(period):
    folder, a, b, pin = WINDOWS[period]
    first, last = map(date.fromisoformat, (a, b))
    days = calendar_days(first, last)
    assert (len(days),sum(days.values())) == ((17,514) if period == "all" else (13,382))
    costs = (0, 200)
    month = {m:{k:Counter() for k in days} for m in costs}
    balance = dict.fromkeys(costs, START)
    previous = dict.fromkeys(costs, None)
    sales = folder / "Sales.csv"
    if period == "all":
        receipt = json.loads((folder / "Screen.json").read_bytes())["trades"]
    else:
        receipt = json.loads((folder / "Receipt.json").read_bytes())["files"]["Sales.csv"]
    with sales.open("rb") as source:
        assert pin == receipt == file_digest(source, "sha256").hexdigest()
    with sales.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if row["rule"] != RULE or row.get("span",row.get("period")) != period:
                continue
            if row["micro"] not in ("0","200"):
                continue
            m = int(row["micro"])
            decision, entry, exit_time = map(stamp, (row["decision"], row["entry"], row["exit"]))
            assert first <= decision.date() <= exit_time.date() <= last
            assert decision.hour % 6 == 0 and entry-decision == timedelta(hours=1)
            assert previous[m] is None or previous[m] < decision
            assert entry <= exit_time <= entry+timedelta(hours=24)
            previous[m] = exit_time
            gross, net = ticks(row["gross"]), ticks(row["net"])
            assert net == ticks(row["credit"]) - ticks(row["debit"]) and gross >= net
            balance[m] += net
            assert balance[m] == ticks(row.get("closed",row.get("settled")))
            values = month[m][exit_time.strftime("%Y-%m")]
            values["sales"] += 1
            values["gross"] += gross
            values["net"] += net
    monthly, summaries = [], []
    for m, data in month.items():
        full, partial = [], []
        for label, values in data.items():
            y, monthno = map(int, label.split("-"))
            complete = int(days[label] == calendar.monthrange(y,monthno)[1])
            (full if complete else partial).append(label)
            g, n = values["gross"], values["net"]
            monthly.append(dict(period=period, micro=m, month=label, days=days[label],
                                full=complete, sales=values["sales"], gross=dollars(g),
                                net=dollars(n), cost=dollars(g-n)))
        active = [k for k in data if data[k]["sales"]]
        gross = sum(v["gross"] for v in data.values())
        net = sum(v["net"] for v in data.values())
        assert START + net == balance[m]
        best = max(active, key=lambda k:data[k]["net"])
        worst = min(active, key=lambda k:data[k]["net"])
        flips = [k for k,v in data.items() if v["gross"] > 0 > v["net"]]
        record = dict(period=period, micro=m, days=sum(days.values()), months=len(days),
                      full=len(full), partial=len(partial), active=len(active),
                      inactive=len(days)-len(active), winning=sum(data[k]["net"]>0 for k in active),
                      losing=sum(data[k]["net"]<0 for k in active),
                      flat_active=sum(data[k]["net"]==0 for k in active),
                      sales=sum(v["sales"] for v in data.values()),
                      gross=dollars(gross), net=dollars(net), cost=dollars(gross-net),
                      final=dollars(balance[m]), worst=worst, worst_net=dollars(data[worst]["net"]),
                      best=best, best_net=dollars(data[best]["net"]),
                      without_best=dollars(balance[m]-data[best]["net"]),
                      gross_positive_net_negative=" ".join(flips) or "none")
        assert record["active"] == record["winning"]+record["losing"]+record["flat_active"]
        for prefix, labels in (("full", full), ("partial",partial)):
            record[prefix+"_active"] = sum(data[k]["sales"]>0 for k in labels)
            record[prefix+"_inactive"] = len(labels) - record[prefix+"_active"]
            record[prefix+"_winning"] = sum(data[k]["net"]>0 for k in labels)
            record[prefix+"_losing"] = sum(data[k]["net"]<0 for k in labels)
        summaries.append(record)
    return monthly, summaries


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Validation requires Python without optimization.")
    rows, totals = [], []
    for period in WINDOWS:
        monthly, summaries = audit(period)
        rows.extend(monthly)
        totals.extend(summaries)
    assert len(rows) == len({(r["period"], r["micro"], r["month"]) for r in rows}) == 60
    assert len(totals) == 4
    write_checked("Months.csv", rows)
    write_checked("Totals.csv", totals)
    print("Two hashes, four calendars,", len(rows), "rows,",
          sum(t["sales"] for t in totals), "settlement records verified")
