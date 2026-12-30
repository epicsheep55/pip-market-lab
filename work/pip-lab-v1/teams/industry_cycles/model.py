"""Industry cycle research. Pure functions, no network access, Python 3.12."""
from __future__ import annotations
import csv
import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
COLUMNS = "NoDur Durbl Manuf Enrgy Chems BusEq Telcm Utils Shops Hlth Money Other".split()
ZERO = (0.0,) * 12
EQUAL = (1.0 / 12,) * 12
INITIAL = 40000.
PAYMENT = 4000.

def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def month(i):
    y, m = divmod(i + 6, 12)
    return f"{1926+y:04d}{m+1:02d}"

def january(y):
    return (y - 1926) * 12 - 6

def parse_months(payload):
    lines = payload.decode("latin1").splitlines()
    indicator = "Average Value Weighted Returns -- Monthly"
    section, = [i for i, line in enumerate(lines) if line.strip() == indicator]
    rows = csv.reader(lines[section + 1:])
    if [f.strip() for f in next(rows)] != ["", *COLUMNS]:
        raise ValueError("Wrong header")
    observations = []
    for row in rows:
        if not row or not any(f.strip() for f in row):
            break
        m = month(len(observations))
        if len(row) != 13 or row[0].strip() != m:
            raise ValueError("Missing, duplicate or misaligned observation at " + m)
        nums = [float(f) for f in row[1:]]
        if any(x in (-99.99,-999) or x <= -100 or not math.isfinite(x) for x in nums):
            raise ValueError("Invalid source value at " + m)
        if m <= "202610":
            observations.append(tuple(x/100 for x in nums))
        else:
            break
    if not observations:
        raise ValueError("Empty section")
    vintage = re.search(r"(\d{6}) CRSP", lines[0]).group(1)
    return observations, vintage

def read_local(path):
    receipt = json.loads((ROOT / "Source.json").read_text())
    if fingerprint(path) != receipt["zip_sha256"]:
        raise ValueError("Archive digest mismatch. Treat as a separate vintage.")
    with ZipFile(path) as archive:
        member, = archive.infolist()
        if member.filename != receipt["member"] or member.file_size != receipt["csv_size"]:
            raise ValueError("Unexpected member")
        blob = archive.read(member)
    if hashlib.sha256(blob).hexdigest() != receipt["csv_sha256"]:
        raise ValueError("Member digest mismatch")
    rows, vintage = parse_months(blob)
    last = month(len(rows)-1)
    if last != "202610" or vintage != last:
        raise ValueError("Withheld. This manifest expects full October 2026 coverage.")
    return rows, dict(first_month=month(0), last_month=last, vintage=vintage,
                      months=len(rows), industries=12, cells=len(rows)*12,
                      missing_cells=0, calendar_gaps=0, unpriced_model_exits=0)

def choose(rows, t, excluded=None):
    if t < 13 or t >= len(rows):
        raise ValueError("Signal or return month unavailable")
    ranks = []
    for i, r in enumerate(zip(*rows[t-13:t-1])):
        if i == excluded:
            continue
        gain = math.prod(1+q for q in r) - 1
        if gain > 0:
            score = gain / math.sqrt(.0001 + sum(q*q for q in r if q < 0))
            ranks.append((-score, i))
    selected = {i for _, i in sorted(ranks)[:3]}
    return tuple(len(ranks)/36 if i in selected else 0.0 for i in range(12))

def allocate(old, available, w, c):
    """Sell amounts in liquidation units. Purchases bear both entry and reserved exit."""
    k = 2 * c / (1-c)
    value = available
    for _ in range(14):
        new_dollars, old_dollars = 0., 0.
        for i, pct in enumerate(w):
            if pct*value > old[i]:
                new_dollars += pct
                old_dollars += old[i]
        solved = (available + k*old_dollars) / (1 + k*new_dollars)
        if math.isclose(solved, value, rel_tol=1e-13, abs_tol=1e-9):
            value = solved
            break
        value = solved
    else:
        raise ArithmeticError("Failed to self-finance rebalance")
    new = tuple(pct*value for pct in w)
    cash = value * max(0., 1.0 - sum(w))
    increases = sum(max(b-a, 0.) for a,b in zip(old,new))
    if not math.isclose(cash + sum(new) + k*increases, available,
                        rel_tol=1e-11, abs_tol=1e-7):
        raise ArithmeticError("Cash conservation")
    return new, cash, increases

@dataclass
class PathResult:
    wealth: list[float]
    payouts: list[float]
    costs: list[float]
    closing_costs: list[float]
    exits: list[int]
    open_positions: list[int]
    buys: list[int]
    cash_share: list[float]
    first_signal: int | None

def simulate(rows, start, n, strategy, c, signals=None, spending="none",
             erased=None):
    """Balances indexed at 0..n. Returns/payouts indexed at 0..n-1."""
    assert strategy in ("adaptive","equal","hold") and 0 <= c < 1
    assert spending in ("none","signal","fixed","inflation")
    assert start+n <= len(rows) and start >= 13
    old = ZERO
    cash = INITIAL
    values = [INITIAL]
    trigger = None
    payouts, costs, exits, buys, opened, cash_share = [], [], [], [], [], []
    closing_costs = []
    charge = 2*c/(1-c)
    for j in range(n):
        t = start+j
        active = ((spending=="signal" and trigger is not None) or
                  (spending in ("fixed","inflation") and j >= 240))
        inflation = 1.03**(j/12) if spending == "inflation" else 1.
        paid = PAYMENT*inflation if active and values[-1] >= (INITIAL+PAYMENT)*inflation else 0.
        available = values[-1] - paid
        if strategy == "hold" and j:
            factor = available / values[-1]
            new = old if paid == 0 else tuple(x*factor for x in old)
            cash, increases = 0., 0.
        else:
            w = signals[t] if strategy == "adaptive" else EQUAL
            new, cash, increases = allocate(old,available,w,c)
        deployed = cash + sum(new)
        assert cash >= 0 and min(new) >= 0 and deployed > 0
        assert math.isclose(deployed + charge*increases + paid, values[-1],
                            rel_tol=1e-11, abs_tol=1e-7)
        closed = sum(x > 0 and y == 0 for x,y in zip(old,new))
        added = sum(x == 0 and y > 0 for x,y in zip(old,new))
        costs.append(c/(1-c)*sum(abs(x-y) for x,y in zip(old,new)))
        old = tuple(x*(1+r) for x,r in zip(new,rows[t]))
        total = cash + sum(old)
        if j == erased:
            ratio = available/total
            old = tuple(x*ratio for x in old)
            cash *= ratio
            total = available
        assert math.isfinite(total) and total > 0
        values.append(total)
        payouts.append(paid)
        closing_costs.append(c/(1-c)*sum(old))
        cash_share.append(cash/total)
        exits.append(closed)
        buys.append(added)
        opened.append(sum(x>0 for x in old))
        if trigger is None and j+1 >= 12 and total-values[-13] >= 48000:
            trigger = j+1
    assert sum(exits) + opened[-1] == sum(buys)
    return PathResult(values,payouts,costs,closing_costs,exits,opened,buys,cash_share,trigger)

def stats(s, n=None):
    if n is None:
        n = len(s.payouts)
    w = s.wealth[:n+1]
    peak, worst, draw_t = w[0], 0., 0
    net = []
    for j in range(1,n+1):
        peak = max(peak, w[j])
        d = w[j] / peak - 1
        if d < worst:
            worst, draw_t = d, j
        net.append(w[j]-w[j-1])
    return dict(ending=w[-1], profit=w[-1]-w[0], average=(w[-1]-w[0])/n,
                cagr=(w[-1]/w[0])**(12/n)-1, max_drawdown=worst, drawdown_month=draw_t,
                months_down=sum(x<0 for x in net), months_4k=sum(x>=4000 for x in net),
                worst_dollar=min(net), first_4k=next((j+1 for j,x in enumerate(net) if x>=4000),None),
                first_48k=next((j for j in range(12,n+1) if w[j]-w[j-12] >= 48000),None),
                first_since_launch=next((j for j in range(12,n+1) if w[j]-w[0]>=4000*j),None),
                final_average_4k=w[-1]-w[0]>=4000*n,
                full_sales=sum(s.exits[:n])+s.open_positions[n-1],
                mean_cash=sum(s.cash_share[:n])/n,
                model_costs=sum(s.costs[:n])+s.closing_costs[n-1])

def payment_stats(s, start, inflation=False):
    n = len(s.payouts)
    if start is None:
        return dict(start=None, eligible=0, count=0, immediate=0, longest=0,
                    paid=0., terminal=s.wealth[-1], reference=None, retained=None,
                    covered_12=None, covered_60=None, earned_60=None, coverage_month_60=None,
                    total_gain=s.wealth[-1]-INITIAL, retained_40k=s.wealth[-1]>=INITIAL)
    paid = s.payouts[start:]
    immediate = next((j for j,x in enumerate(paid) if x==0.), len(paid))
    run = longest = 0
    for x in paid:
        run = run+1 if x>0 else 0
        longest = max(longest, run)
    ref = s.wealth[start]
    threshold = ref*(1.03**((n-start)/12) if inflation else 1.)
    covered = len(paid) >= 60
    return dict(start=start,eligible=len(paid),count=sum(x>0 for x in paid),
                immediate=immediate,longest=longest,paid=sum(paid),
                terminal=s.wealth[-1],reference=ref,retained=s.wealth[-1]>=threshold,
                covered_12=immediate>=12 if len(paid)>=12 else None,
                covered_60=immediate>=60 if covered else None,
                earned_60=s.wealth[start+60]>=ref if covered else None,
                coverage_month_60=s.wealth[start+60] if covered else None,
                total_gain=s.wealth[-1]+sum(paid)-INITIAL,
                retained_40k=s.wealth[-1] >= INITIAL*(1.03**(n/12) if inflation else 1))
