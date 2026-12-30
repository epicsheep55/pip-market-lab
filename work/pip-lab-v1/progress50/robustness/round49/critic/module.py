"""PIP-396. Independent, exact replay of recorded settlement arithmetic only."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "ideas" / "round47"
RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
AGREEMENT = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
PANELS = tuple(product(("binance", "kucoin"), ("0","200")))
START = {"full":datetime(2025,8,1,tzinfo=UTC), "restart":datetime(2026,8,1,tzinfo=UTC)}
END = datetime(2026,12,1,tzinfo=UTC)
H = timedelta(hours=1)
SCALE = 10**12


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def amount(text):
    x = Decimal(text)
    require(x.is_finite(), "Non-finite settlement")
    a, b = x.as_integer_ratio()
    units, remainder = divmod(a*SCALE, b)
    require(not remainder, "Unrepresented settlement amount")
    return units


def money(n):
    a,b = divmod(abs(n),SCALE)
    return ("-" if n<0 else "") + f"{a}.{b:012d}"


def at(text):
    moment = datetime.fromisoformat(text)
    require(moment.strftime("%Y-%m-%dT%H:00Z") == text and moment.minute == 0, "Invalid UTC hour")
    return moment


def checked(name, pin):
    path = ROOT / name
    with path.open("rb") as f:
        digest = sha256()
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    require(digest.hexdigest() == pin, "Changed file "+name)
    return path


def verified_ledger(key, account, purchases, rows):
    require(int(account["sales"]) == len(rows) == len(purchases), "Missing purchase or sale")
    require(account["missing"] == account["unresolved"] == "0" and
            not account["problem"] and amount(account["outstanding_debit"]) == 0, "Unresolved settlement")
    window, _, micro = key
    cash, fixed = 8*SCALE, int(micro)*10**6
    previous = START[window] - H
    events = []
    for identity, row in zip(purchases, rows, strict=True):
        d, entry, exit_at = [at(row[k]) for k in ("decision","entry","exit")]
        require((row["decision"], row["symbol"]) == identity, "Wrong purchase")
        require(previous < d and d.hour % 6 == 0 and d+H == entry <= exit_at < END, "Invalid date order")
        require((row["reason"]=="time" and exit_at==entry+24*H) or
                (row["reason"]=="stop" and exit_at<entry+24*H), "Invalid recorded sale time")
        previous = exit_at
        q,buy,sell,debit,credit,cap = [amount(row[k]) for k in ("units","buy","sell","debit","credit","cap")]
        require(min(q,buy,sell,credit)>0 and 0<debit<=cap<=62*SCALE//100 and 10*cap<=cash, "Invalid trade")
        require(q*buy*1001 == (debit-fixed)*1000*SCALE and q*sell*999 == (credit+fixed)*1000*SCALE,
                "Settlement terms conflict")
        gain = credit - debit
        cash += gain
        require(amount(row["net"])==gain and amount(row["settled"])==cash,"Inconsistent settlement")
        events.append((entry,exit_at,row["symbol"],gain))
    require(cash == amount(account["cash"]) == amount(account["remaining_cash"]) and
            cash - 8*SCALE == amount(account["gross"]) - amount(account["cost"]), "Ending cash mismatch")
    return events


def load():
    release = json.loads(checked("Release.json",RELEASE).read_text(encoding="ascii"))
    receipt = json.loads(checked("Agreement.json",AGREEMENT).read_text(encoding="ascii"))
    require(release["agreement"] == release["files"]["Agreement.json"] == AGREEMENT, "Release mismatch")
    keys = {(w,*p) for w in START for p in PANELS}
    def source(table):
        name = table+".csv"
        pin = receipt["files"][name]
        require(release["files"][name] == pin, "File fingerprint disagreement")
        count = 0
        with checked(name,pin).open(encoding="ascii",newline="") as f:
            for row in csv.DictReader(f,strict=True):
                key = row["window"], row["feed"], row["micro"]
                require(key in keys, "Unrecognized ledger")
                count += 1
                yield key, row
        require(count == release["verified"][table] == receipt["verified"][table], "Wrong row count")
    accounts = list(source("Accounts"))
    require(len(accounts) == len(keys) and dict(accounts).keys()==keys, "Missing or duplicate account")
    clocks = {k:START[k[0]] for k in keys}
    purchases = {k:[] for k in keys}
    for k, r in source("Reviews"):
        require(at(r["decision"]) == clocks[k] and r["status"] in
                ("blank","close","open","late","busy","bought"), "Missing or malformed review")
        clocks[k] += 6*H
        if r["status"] == "bought":
            purchases[k].append((r["decision"],r["symbol"]))
    require(all(t == END for t in clocks.values()), "Incomplete calendar")
    sales = {k:[] for k in keys}
    for k,row in source("Sales"):
        sales[k].append(row)
    histories = {k:verified_ledger(k, account, purchases[k], sales[k]) for k,account in accounts}
    # Independent restart balances have a different initial cash history.
    # All underlying sale fields must match, without adding these rows again.
    def terms(rows):
        return [{k:v for k,v in r.items() if k not in ("window","settled")} for r in rows]
    repeats = 0
    for panel in PANELS:
        final = [r for r in sales["full",*panel] if at(r["exit"]) >= START["restart"]]
        require(terms(final)==terms(sales["restart",*panel]), "Unexpected restart difference")
        repeats += len(final)
    require(repeats==release["restart_reused_sales"]==96,"Restart count")
    return {panel:histories["full",*panel] for panel in PANELS}


def ordinal(t):
    return (t.year-2025)*12+t.month-8


def month(i):
    year, zero = divmod(i+7,12)
    return f"{2025+year:04d}-{zero+1:02d}"


def strongest(values):
    return min((k for k,v in values.items() if v>0), key=lambda k:(-values[k], k), default=None)


def results(events):
    # Compute each omission from retained rows. For no strictly positive
    # contribution, None cannot match a date, ticker or individual sale.
    by_sale, by_coin, by_month = {}, Counter(), Counter()
    for _,exit_at,coin,gain in events:
        require(exit_at not in by_sale, "Repeated settlement")
        by_sale[exit_at] = gain
        by_coin[coin] += gain
        by_month[ordinal(exit_at)] += gain
    sale, coin, period = (strongest(record) for record in (by_sale,by_coin,by_month))
    amounts = [sum(by_sale.values()),
               sum(g for _,x,_,g in events if x != sale),
               sum(g for _,_,s,g in events if s != coin),
               sum(g for _,x,_,g in events if ordinal(x) != period)]
    return [len(events), *map(money, amounts)]


def windows(events):
    # Assign each settlement to every eligible four-month start directly.
    buckets = [{"all":[], "clean":[]} for _ in range(13)]
    for trade in events:
        entered, exited = map(ordinal,trade[:2])
        require(0<=entered<=exited<16 and trade[0]<=trade[1], "Out-of-calendar settlement")
        for first in range(max(0,exited-3), min(12,exited)+1):
            buckets[first]["all"].append(trade)
            if entered >= first:
                buckets[first]["clean"].append(trade)
    return {month(i):{kind:results(entries) for kind,entries in group.items()}
            for i,group in enumerate(buckets)}


def analyze(cases):
    return {"|".join(panel):windows(events) for panel,events in load().items()}
