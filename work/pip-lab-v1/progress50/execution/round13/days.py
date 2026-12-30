"""UTC coverage only. An account is (calendar, method, charge). No prices or calls."""
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode):
    raise RuntimeError("Run with Python 3.12 -B")
folder = Path(__file__).resolve().parents[2] / "support"
receipt = (folder / "Receipt.json").read_bytes()
assert hashlib.sha256(receipt).hexdigest() == "d9f79f605e321de5083c6d04c6fa45506df03dc7f08002d3b5bb0ce8e531561f"
pins = json.loads(receipt)["files"]
venues = {"early":"Binance","later":"KuCoin","recent":"KuCoin"}
accounts = list(product(venues, ("weekly","confirmed","plurality"), ("0","200")))


def select(name):
    path = folder / name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == pins[name]
    with path.open(encoding="ascii",newline="") as f:
        for r in csv.DictReader(f,strict=True):
            k = r["period"],r["strategy"],r["micro"]
            if k in accounts:
                yield k,r


def stamp(s):
    dt = datetime.fromisoformat(s)
    assert dt.tzinfo == UTC and dt.strftime("%Y-%m-%dT%H:00Z") == s and not dt.minute
    return dt


hour = timedelta(hours=1)
trips = []
for k,r in select("Sales.csv"):
    a,b = stamp(r["entry"]),stamp(r["exit"])
    assert 0 <= (b-a)/hour <= 24 and r["reason"] == ("time" if b-a == 24*hour else "stop")
    days = {(a+i*hour).date() for i in range((b-a)//hour+1)}
    assert days == {a.date(),b.date()}  # Independent endpoint check for holds up to 24h.
    trips.append((k,r["symbol"],{(venues[k[0]],r["symbol"],day) for day in days}))
expected = {k:int(r["sales"]) for k,r in select("Accounts.csv")}
assert len(expected)==18 and Counter(k for k,_,_ in trips) == expected


def shared(rows):
    return {day for _,_,days in rows for day in days}


def summary(rows):
    return (len(rows),sum(len(days) for _,_,days in rows),
            len({(k,day) for k,_,days in rows for day in days}),len(shared(rows)))


groups = {p:[r for r in trips if r[0][0]==p] for p in venues}
groups["KuCoin"] = groups["later"] + groups["recent"]
groups["both"] = trips
groups["later weekly base"] = [r for r in trips if r[0]==("later","weekly","0")]
assert summary(trips) == (1915,3824,3644,1012)
assert sum(len(days)==1 for _,_,days in trips) == 6
assert shared(groups["recent"]) <= shared(groups["later"])
assert sum(summary([r for r in trips if r[0]==k])[-1] for k in accounts)==3644

if sys.argv[1:] == ["--days"]:
    out = csv.writer(sys.stdout,lineterminator="\n")
    out.writerow(("venue","base","day_utc"))
    out.writerows(sorted(shared(trips)))
else:
    assert not sys.argv[1:]
    print("Scope | rows | separate | within accounts | shared")
    for label, bucket in groups.items():
        for tag, rows in (("",bucket),(" ZEC",[r for r in bucket if r[1]=="ZEC"])):
            print(label+tag,*summary(rows),sep=" | ")
    for k in accounts:
        print("/".join(k),*summary([r for r in trips if r[0]==k]),sep=" | ")
