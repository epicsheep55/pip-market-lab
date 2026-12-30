"""Strict source checks. No Internet, accounts, live rules, or writing price series."""
from __future__ import annotations
import hashlib, json, sys, importlib.util
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_EVEN, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DAY = timedelta(days=1)
getcontext().prec = 50
getcontext().rounding = ROUND_HALF_EVEN
NAMES = "SPY QQQ NVDA GOOGL BTC ETH".split()

def check(flag, detail):
    if not flag:
        raise ValueError(detail)

def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def verify():
    receipt = json.loads((ROOT/'Sources.json').read_text('utf8'))
    for name, expected in {**receipt['reference'], **receipt['inputs']}.items():
        check(sha(ROOT/name) == expected, 'Unpriced or modified source or contract: '+name)
    return receipt['inputs']

@dataclass(frozen=True)
class Event:
    equity: date
    coin: date
    values: tuple
    volume: tuple

@dataclass(frozen=True)
class Month:
    id: str
    start: date
    prior: tuple
    growth: tuple
    first: Event
    fifth: Event
    pay_marks: tuple
    last: Event
    days: tuple

def load():
    pins = verify()
    # Reuse only PIP-240's already verified input validation helpers.
    spec = importlib.util.spec_from_file_location("verified_inputs", ROOT/'../one_portfolio/inputs.py')
    old = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = old
    spec.loader.exec_module(old)
    def source(path):
        return old.read((ROOT/path).resolve(), pins[path])
    raw = source('../../multi_asset/Adjusted.csv')
    spy = old.stock(raw)
    stream = old.rows(raw)
    cols = next(stream)
    idx = [cols.index(a) for a in NAMES[:4]]
    stocks = {date.fromisoformat(row[0]):tuple(old.number(row[i]) for i in idx) for row in stream}
    check(len(stocks)==2902 and list(stocks)==list(spy), 'US session discrepancy')
    check(all(v[0]==spy[d] for d,v in stocks.items()), 'SPY discrepancy')
    coins = [old.old_coin(source('../../three_places/prices/'+s+'.csv'),
                          source('../../three_places/support/'+s+'.csv')) for s in NAMES[4:]]
    def vol(d):
        return tuple(m[d-DAY][2] for m in coins)
    def mark(d):
        matches = [stocks[d-k*DAY] for k in range(4) if d-k*DAY in stocks]
        check(matches, 'US mark unavailable '+str(d))
        return matches[0] + tuple(m[d][1] for m in coins)
    def session(d):
        return Event(d, d+DAY, stocks[d]+tuple(m[d+DAY][0] for m in coins), vol(d))
    result = []
    for start in old.months(date(2020,1,1), date(2026,6,1)):
        finish = old.next_month(start)-DAY
        days = tuple((start+i*DAY,mark(start+i*DAY)) for i in range(finish.day))
        trading = [d for d,q in days if d in stocks]
        check(17<=len(trading)<=23 and trading[4]>trading[0]+DAY, 'US execution calendar')
        prior = mark(start-DAY)
        older = mark((start-DAY).replace(day=1)-DAY)
        growth = tuple(a/b-1 for a,b in zip(prior, older, strict=True))
        result.append(Month(start.strftime('%Y-%m'), start, prior, growth, session(trading[0]),
                            session(trading[4]), mark(trading[4]-DAY),
                            Event(trading[-1], finish, mark(finish), vol(finish)), days))
    check(len(result)==78, 'Calendar length')
    return result
