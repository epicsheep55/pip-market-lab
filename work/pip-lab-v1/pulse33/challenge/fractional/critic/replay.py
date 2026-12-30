"""Fractional ETF comparison in cents, integer nanounits and exact rational rates."""
import csv
from datetime import date
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
import itertools
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TABLE = HERE.parents[3]/"multi_asset"
PLAN = "812302579a67f4308df5c3b632fea1545d479f11bb3a35909535ec93bd7abf15"
DAILY = "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
SOURCE = "c8be39ee637dfcdd91b06f71c8f6e8f240067595bd2929b591ceaf2380f2fe51"
NANO = 10**9
INITIAL = 800
COST = {"Base": (5,0), "Spread": (20,0), "Ticket": (20,35)}
TARGET = {"Pair": (300,300), "SPY": (600,0), "IWM": (0,600),
          "Cap": (80,80), "Legacy": (300,300), "Cash": (0,0)}
NAMES = ("SPY","IWM")


def require(value, label):
    if not value:
        raise ValueError(label)


def sealed(path, pin):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == pin, path.name)
    return data


def rates():
    sealed(HERE.parent/"Plan.md", PLAN)
    receipt = json.loads(sealed(TABLE/"Source.json", SOURCE))
    require(receipt["daily_sha256"] == DAILY, "archive pin")
    reader = csv.DictReader(StringIO(sealed(TABLE/"Adjusted.csv", DAILY).decode("ascii")))
    require(reader.fieldnames == ["Date"] + receipt["symbols"], "schema")
    groups = {}
    previous = None
    count = 0
    for row in reader:
        day = row["Date"]
        require(previous is None or previous < day, "unordered or duplicated date")
        previous = day
        count += 1
        if not "2020-01-01" <= day <= "2026-06-30":
            continue
        require(date.fromisoformat(day).weekday() < 5, "non-session")
        quotes = {s: F(row[s])*100 for s in NAMES}
        require(min(quotes.values())>0, "nonpositive input")
        groups.setdefault(day[:7], []).append((day, quotes))
    months = [f"{2020+i//12}-{i%12+1:02d}" for i in range(78)]
    require(count == receipt["sessions"] and list(groups) == months, "calendar")
    require(all(15<=len(rows)<=23 for rows in groups.values()), "session count")
    require(groups["2020-01"][0][0]=="2020-01-02" and groups["2024-01"][0][0]=="2024-01-02"
            and groups["2026-06"][-1][0]=="2026-06-30", "boundaries")
    return groups


def ceildiv(num, den):
    return -(-num//den)


def charges(nanos, cents, flat):
    # CAT and SEC are independent fee types. One ceiling for each account day.
    cat = ceildiv(sum(nanos.values()) * 3, 10000*NANO)
    sec = ceildiv(sum(cents.values()) * 206, 10000000)
    return {"cat":cat,"sec":sec,"ticket":len(nanos)*flat}


def sale(nanos, quotes, bp, flat):
    receipts = {}
    for symbol, qty in nanos.items():
        price = quotes[symbol]
        require(price > 0 and qty>0, "unknown sale")
        receipts[symbol] = qty*price*(10000-bp)//(NANO*10000)
    return receipts, charges(nanos, receipts, flat)


def decimal(value, digits=2):
    amount = round(F(value)*10**digits)
    units, part = divmod(abs(amount), 10**digits)
    return ("-" if amount<0 else "")+ f"{units}.{part:0{digits}d}"


def path(groups, start, policy, cost):
    bp, flat = COST[cost]
    entry, entry_px = groups[start][0]
    asked = {s:c for s,c in zip(NAMES,TARGET[policy],strict=True) if c}
    accepted = {s:c for s,c in asked.items() if c>=100 and (policy!="Legacy" or c>=2500)}
    units = {}
    for symbol, cents in accepted.items():
        purchase = entry_px[symbol]*F(10000+bp,10000)
        units[symbol] = cents*NANO//purchase
        require(0<units[symbol]*purchase<=cents*NANO<(1+units[symbol])*purchase, "quantity")
    entry_fees = charges(units,{},flat)
    insufficient = sum(accepted.values())+sum(entry_fees.values()) > INITIAL
    if insufficient:
        units.clear()
        accepted.clear()
        entry_fees = charges(units,{},flat)
    available = INITIAL-sum(accepted.values())-sum(entry_fees.values())
    require(0<=available<=INITIAL, "unfunded")
    previous = peak = INITIAL
    max_drop = F(0)
    marks = []
    for month, sessions in groups.items():
        if month<start:
            continue
        day, quotes = sessions[-1]
        require(day>entry, "future price needed")
        receipts, exit_fees = sale(units, quotes, bp, flat)
        value = available + sum(receipts.values()) - sum(exit_fees.values())
        if month=="2026-06":
            require(set(receipts)==set(units) and all(c>=100 for c in receipts.values()), "unverified exit")
        peak = max(peak,value)
        max_drop = max(max_drop,F(peak-value,peak))
        marks.append([day,value,value-previous])
        previous = value
    paid = sum(entry_fees.values())+sum(exit_fees.values())
    require(previous>=0 and previous-INITIAL == sum(receipts.values())-sum(accepted.values())-paid
           == sum(m[2] for m in marks), "cash reconciliation")
    require(len(marks)==(78 if start=="2020-01" else 30), "complete horizon")
    low = min(marks,key=lambda row:row[2])
    return {"start":start, "policy":policy, "cost":cost, "initial_cents":INITIAL, "entry_day":entry,
        "entry_cents":accepted, "adjusted_nanounits":units,"before_sale_cents":available,
        "simulated_buys":len(units), "simulated_sales":len(receipts),
        "skipped":len(asked)-len(units), "insufficient":int(insufficient), "missing":0,
        "entry_fees_cents":entry_fees, "exit_fees_cents":exit_fees,"total_fees_cents":paid,
        "sales_by_fund_cents":receipts, "months":len(marks), "first12_cents":marks[11][1],
        "later_change_cents":previous-marks[11][1], "terminal_cents":previous,"net_cents":previous-INITIAL,
        "losses":sum(r[2]<0 for r in marks), "worst_month":low[0][:7] if low[2]<0 else None,
        "worst_change_cents":min(0,low[2]), "drawdown_fraction":str(max_drop),
        "drawdown_pct":decimal(100*max_drop,8), "monthly":marks}


def verify():
    groups = rates()
    accounts = {k:path(groups,*k) for k in itertools.product(("2020-01","2024-01"), TARGET, COST)}
    require(len(accounts)==36, "case count")
    comparisons = []
    for start, cost in itertools.product(("2020-01","2024-01"), COST):
        cases = {p:accounts[start,p,cost] for p in TARGET}
        pair = cases["Pair"]
        for p,n in (("Cap",2),("Legacy",2),("Cash",0)):
            r = cases[p]
            require(r["skipped"]==n and r["terminal_cents"]==INITIAL and r["simulated_buys"]==0
                    and all(m[1:]==[INITIAL,0] for m in r["monthly"]), "idle policy")
        differences = {p:pair["terminal_cents"]-cases[p]["terminal_cents"] for p in ("SPY","IWM","Cash")}
        lower = F(pair["drawdown_fraction"]) < F(cases["SPY"]["drawdown_fraction"])
        comparisons.append({"start":start,"cost":cost,"pair_minus_cents":differences,
                "lower_drawdown":lower,"passed":lower and differences["SPY"]>0 and differences["Cash"]>0})
    return {"research_only":True,"orders":0,"lead_plan_sha256":PLAN,"input_sha256":DAILY,
            "monthly_columns":["last_us_close","liquidation_cents","change_cents"],
            "cases":list(accounts.values()),"comparisons":comparisons}


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
