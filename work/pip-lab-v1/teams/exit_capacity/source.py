"""PIP-220 local evidence, eligibility and lot mechanics. No online dependencies."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import statistics
from datetime import UTC, datetime
from decimal import Decimal as Z, ROUND_CEILING, ROUND_FLOOR, getcontext
from pathlib import Path
from typing import NamedTuple

getcontext().prec = 60
HERE = Path(__file__).resolve().parent
VENUE = HERE.parent.parent / "venue_public"
RULEDIR = HERE.parent / "spot_fit_213"
REPORT = HERE.parent / "income_retest" / "ledger"
COINS = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
H = 3600
ZERO = Z(0)
STARTING = Z(40000)
RATE = Z("0.0775")
CHARGE = Z("0.001")
STOP = Z("0.85")
CENT = Z("0.01")


def epoch(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())


FIRST, START, CHECK, PRIOR, END = map(epoch, (
    "2025-07-25", "2025-08-01", "2026-08-01", "2026-12-01", "2026-12-28"))
DATES = (CHECK, PRIOR, END)
TIMES = (
    ("year", START, CHECK, 12),
    ("following", CHECK, PRIOR, 4),
    ("sixteen", START, PRIOR, 16),
    ("partial", PRIOR, END, 0),
)
MANIFEST = "da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e"
PUBLIC = {
    "kucoin_rules.json": "b7d1db0e2c2223ead33e1974795735df76aae3440b33b98928e2dbf50732e74d",
    "kucoin_quotes.json": "7c70eb33bd7408f43a697cba945949b2c564abc43c9004054e6962d2f3e2ae76",
}
NUM = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?")


def display(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%HZ")


def mon(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m")


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def read(path, pin=None):
    data = path.read_bytes()
    need(path.resolve() == path and (pin is None or digest(data) == pin), "input " + path.name)
    return data


def string_to_num(v):
    need(type(v) is str and len(v) <= 72 and NUM.fullmatch(v), "decimal format")
    x = Z(v)
    need(x.is_finite() and x > 0, "nonpositive")
    return x


def distinct(items):
    d = dict(items)
    need(len(d) == len(items), "duplicate key")
    return d


class Bar(NamedTuple):
    o: Z
    h: Z
    l: Z
    c: Z
    volume: Z
    trade: Z


class Pair(NamedTuple):
    tick: Z
    lot: Z
    base_min: Z
    base_max: Z
    min_value: Z
    max_value: Z


class Ticket(NamedTuple):
    price: Z
    units: Z
    gross: Z
    debit: Z
    reject: str


def decode(blob, start=FIRST, end=END):
    need(blob.endswith(b"\n") and b"\r" not in blob and b'"' not in blob, "csv framing")
    rows = csv.reader(io.StringIO(blob.decode("ascii")), strict=True)
    need(next(rows, None) == "epoch open high low close volume turnover".split(), "header")
    bars = {}
    for t in range(start, end, H):
        row = next(rows, None)
        need(row is not None and len(row) == 7 and row[0] == str(t), "chronology")
        b = Bar(*map(string_to_num, row[1:]))
        need(b.l <= min(b.o,b.c) <= max(b.o,b.c) <= b.h, "range")
        need(b.l * b.volume <= b.trade <= b.h * b.volume, "turnover")
        bars[t] = b
    need(next(rows, None) is None, "extra")
    return bars


def market():
    receipt = json.loads(read(VENUE / "Manifest.json", MANIFEST), object_pairs_hook=distinct)
    need(receipt["calls"] == 63 and receipt["stopped"] is False and
         receipt["missing"] == {s:0 for s in COINS}, "coverage")
    result = {}
    for s in COINS:
        name = f"{s}.csv"
        result[s] = decode(read(VENUE / name, receipt["files"][name]))
    need(all(len(v) == 12504 for v in result.values()), "bar count")
    return result


def lot_rules():
    data = [json.loads(read(RULEDIR / name, pin), object_pairs_hook=distinct)["items"]
            for name,pin in PUBLIC.items()]
    references = {r["symbol"]:r for r in data[1]}
    result = {}
    for row in data[0]:
        s = row["baseCurrency"]
        need(s in COINS and s not in result and row["symbol"] == s+"-USDT" and
             row["enableTrading"] is True and row["quoteCurrency"] == row["feeCurrency"] == "USDT",
             "market terms")
        quote = references[row["symbol"]]
        need(Z(quote["takerFeeRate"]) == CHARGE and
             Z(quote["takerCoefficient"]) == Z(row["takerFeeCoefficient"]) == 1, "fee")
        names = "priceIncrement baseIncrement baseMinSize baseMaxSize minFunds quoteMinSize quoteMaxSize"
        tick,step,bmin,bmax,floor,qmin,qmax = (Z(row[k]) for k in names.split())
        need(tick > 0 and step > 0 and 0 < bmin <= bmax and 0 < max(floor,qmin) <= qmax, "lot")
        result[s] = Pair(tick, step, bmin, bmax, max(floor,qmin), qmax)
    need(len(result) == len(COINS) == len(references), "terms count")
    return result


def choose(bars, t):
    """Prior closed bars only, matching PIP-217 binary64 order of operations."""
    up = []
    down = []
    bulls = 0
    for s in COINS:
        values = [float(bars[s][k].c) for k in range(t-168*H,t,H)]
        r24 = values[-1]/values[-25]-1
        if r24 > 0:
            bulls += 1
            if values[-1]/values[-7]-1 > 0:
                up.append((-r24,s))
        mean = statistics.fmean(values[-24:])
        sigma = math.sqrt(statistics.fmean((v-mean)**2 for v in values[-24:]))
        zscore = (values[-1]-mean)/sigma if sigma > 0 else 0.
        increments = [x-y for y,x in zip(values[-15:-1],values[-14:])]
        absolutes = sum(map(abs,increments))
        ratio = sum(max(z,0) for z in increments)/absolutes if absolutes else .5
        if zscore < -1.75 and ratio < .4:
            down.append((zscore,s))
    share = bulls / len(COINS)
    eligible = up if share >= .6 else down if share <= .4 else []
    return min(eligible)[1] if eligible else None


def multiple(quantity, unit, up=False):
    return (quantity/unit).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)*unit


def ticked(r, raw, bp, buy=False):
    need(raw > 0 and type(bp) is int and 0 <= bp < 10000, "raw")
    return multiple(raw*(10000+(bp if buy else -bp))/10000, r.tick, buy)


def legal(r, price, amount):
    return (price > 0 and price % r.tick == 0 and r.base_min <= amount <= r.base_max
            and amount % r.lot == 0 and r.min_value <= amount*price <= r.max_value)


def order(r, quote, turnover, budget, bp):
    p = ticked(r, quote, bp, True)
    q = multiple(budget/(p*(1+CHARGE)),r.lot)
    val = p*q
    cost = val*(1+CHARGE)
    lower = ticked(r,p*STOP,bp)
    reject = ""
    if not legal(r,p,q):
        reject = "lot"
    elif not legal(r,lower,q):
        reject = "stop_lot"
    elif val*100 > turnover:
        reject = "turnover"
    need(cost <= budget < (q+r.lot)*p*(1+CHARGE), "quantity rounding")
    return Ticket(p,q,val,cost,reject)


def offer(r, px, left, available):
    """Use whole base steps and keep an eligible remainder. None removes only the turnover cap."""
    need((available is None or available >= 0) and left > 0 and left%r.lot == 0, "inventory")
    if px <= 0:
        return ZERO
    need(px % r.tick == 0, "sale price")
    upper = r.max_value if available is None else min(available,r.max_value)
    lo = multiple(max(r.base_min,r.min_value/px),r.lot,True)
    size = multiple(min(r.base_max,left,upper/px),r.lot)
    if 0 < left-size < lo:
        size = left-lo
    if not legal(r,px,size):
        return ZERO
    need(0 < size <= left and size*px <= upper and
         (size == left or left-size >= lo), "sale size")
    return size


class Allowance:
    """One pool per symbol, renewed once at the next hourly event."""
    def __init__(self, prior):
        self.left = {s:b.trade/100 for s,b in prior.items()}

    def spend(self, name, gross):
        need(0 <= gross <= self.left[name], "turnover budget")
        self.left[name] -= gross
