"""PIP-407. Analytic lower certificates and direct retained-sale witnesses."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[3]
PIN = "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7"
SEAL = "6644f67033bc75f6f535644b839bc27f29302295c95224484d73ae9a043ab504"
PANELS = (("kucoin","0"), ("kucoin","200"), ("binance","0"), ("binance","200"))
UNIT = 10**12


def require(flag, issue):
    if not flag:
        raise ValueError(issue)


def integer(text):
    val = Decimal(text)
    require(val.is_finite(), "Missing amount")
    a,b = val.as_integer_ratio()
    x,left = divmod(a*UNIT,b)
    require(not left, "Unexpected precision")
    return x


def archive():
    require(sha256((ROOT/"robustness/round51/Seal.json").read_bytes()).hexdigest()==SEAL, "PIP-404 seal")
    raw = (ROOT/"ideas/round47/Sales.csv").read_bytes()
    require(sha256(raw).hexdigest()==PIN, "Changed sales archive")
    sales = [[] for _ in PANELS]
    cash = [8*UNIT]*4
    busy = [datetime(2025,7,31,23,tzinfo=UTC)]*4
    for row in csv.DictReader(StringIO(raw.decode("ascii")), strict=True):
        if row["window"]!="full":
            continue
        i = PANELS.index((row["feed"],row["micro"]))
        d,t,e = (datetime.fromisoformat(row[k]) for k in ("decision","entry","exit"))
        require(busy[i]<d and d+timedelta(hours=1)==t<=e<datetime(2026,12,1,tzinfo=UTC)
                and t.utcoffset()==timedelta(0), "Invalid chronology")
        busy[i] = e
        debit,credit = integer(row["debit"]),integer(row["credit"])
        require(min(debit,credit)>0, "Missing sale")
        amount = credit - debit
        cash[i] += amount
        require(amount==integer(row["net"]) and cash[i]==integer(row["settled"]), "Ledger mismatch")
        sales[i].append((t.date().isoformat(),amount))
    require(list(map(len,sales))==[148,148,143,143], "Incomplete full histories")
    return sales


def grouped(sales):
    values = []
    for ledger in sales:
        days = Counter()
        for date,profit in ledger:
            days[date] += profit
        values.append(days)
    return values


def remaining(sales, dates):
    # Validate the witness on the original rows, bypassing the grouped scores.
    chosen = set(dates)
    require(len(chosen)==len(dates), "Duplicate date in witness")
    return [sum(gain for day,gain in ledger if day not in chosen) for ledger in sales]


def capacity(values, universe, indices, k):
    """Largest possible sum of normalized contributions on AT MOST k dates."""
    gains = [sum(ledger.values()) for ledger in values]
    require(all(gains[i]>0 for i in indices), "Nonpositive denominator")
    scores = [sum(Fraction(values[i][day],gains[i]) for i in indices) for day in universe]
    return sum(sorted((s for s in scores if s>0),reverse=True)[:k],Fraction())


def witness(values, universe, k):
    # Use the strongest k-1 contributions to base KuCoin, then the first
    # chronologically available day covering *every* outstanding deficit.
    days = sorted(universe,key=lambda d:(-values[0][d],d))
    prefix = days[:k-1]
    needed = [sum(v.values())-sum(v[d] for d in prefix) for v in values]
    for day in sorted(universe.difference(prefix)):
        if all(v[day]>=gap for gap,v in zip(needed,values)):
            return sorted(prefix+[day])
    return None


def analyze():
    start = monotonic()
    sales = archive()
    values = grouped(sales)
    keys = [set(v) for v in values]
    require(all(sum(v.values())>0 for v in values), "A ledger was nonpositive")
    output = {}
    for label,universe,k,indices in (
        ("common",set.intersection(*keys),6,(0,)),
        ("union",set.union(*keys),5,(0,2)),
    ):
        require(len(universe)<100000 and k<=7, "Audit bound")
        # Any successful deletion must remove >= 100% of each specified
        # ledger's gain. Summing dimensionless shares is a necessary condition.
        ceiling = capacity(values,universe,indices,k-1)
        require(ceiling < len(indices), "Lower bound not proved")
        days = witness(values,universe,k)
        require(days and len(days)==k and set(days)<=universe, "No witness found")
        require(max(remaining(sales,days))<=0, "Retained ledger still positive")
        output[label] = {"lower":k,"upper":len(days),"dates":days}
    if monotonic()-start >= 30:
        raise TimeoutError("Inconclusive after the verification time limit")
    return output
