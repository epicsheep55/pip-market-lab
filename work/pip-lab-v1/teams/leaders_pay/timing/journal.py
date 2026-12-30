"""PIP-293 independent, offline, order-based settlement accounting."""
from collections import defaultdict
import csv
from decimal import Decimal as D, getcontext, ROUND_FLOOR
from hashlib import sha256
from pathlib import Path
import importlib.util
import io
import json
import math
import sys

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
LAB = HERE.parents[2]
SOURCE = LAB/'multi_asset'
SCHEDULE = LEAD.parent/'company_only/results/Signals.csv'
PINS = {
    HERE/'Plan.md': 'b27b720e1a01db643c3f6be44303af5ed166324920b664e184050b929c7195f3',
    SOURCE/'source.py': '41f151d4a6217ebe5ef29154a984f82e1ef8825f0512bdd415144bd5ed1b0a82',
    SOURCE/'Daily.parquet': '89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b',
    SCHEDULE: '75acca3a6878b382060147452a7764c0db4d21a0ff5ac902336d9be08712354e',
}
getcontext().prec = 38
ZERO = D(0)
ONE = D(1)
GOAL = D('4000')
BUDGET = D('40000')
FLOOR = D('80000')
CENT = D('0.01')
EPS = D('0.00001')


def require(ok, problem):
    if not ok:
        raise ValueError(problem)


def hash_file(f):
    require(f.resolve() == f and f.is_relative_to(LAB), 'invalid file')
    return sha256(f.read_bytes()).hexdigest()


def export(name, result):
    dst = HERE / name
    require(dst.resolve() == dst and dst.parent == HERE, 'invalid destination')
    if name.endswith('.csv'):
        stream = io.StringIO()
        writer = csv.DictWriter(stream, list(result[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(result)
        data = stream.getvalue().encode('ascii')
    else:
        data = (json.dumps(result, sort_keys=True, indent=2, allow_nan=False, default=str)+'\n').encode('ascii')
    if not dst.exists():
        with dst.open('xb') as stream:
            stream.write(data)
    require(dst.read_bytes() == data, 'altered output '+name)
    return hash_file(dst)


def read_csv(f):
    with f.open(encoding='ascii', newline='') as stream:
        return list(csv.DictReader(stream))


def history():
    for f, expected in PINS.items():
        require(hash_file(f) == expected, 'changed '+f.name)
    spec = importlib.util.spec_from_file_location('archive', SOURCE/'source.py')
    arc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(arc)
    days = arc.session_set()
    require(len(days) == 2902 and days == sorted(set(days)), 'sessions')
    by_month = defaultdict(list)
    for day in days:
        if '2015-12' <= day[:7] <= '2026-06':
            by_month[day[:7]].append(day)
    require(len(by_month) == 127, 'months')
    roster = {(r['group'], r['year']):r['top'].split('+') for r in read_csv(SCHEDULE)}
    tickers = sorted({'QQQ'}.union(*roster.values()))
    con, table = arc.open_file()
    try:
        panel = table.project(','.join('"'+x+'"' for x in ['Date']+tickers)).filter(
            '"Date" BETWEEN DATE \'2015-12-01\' AND DATE \'2026-06-30\'').order('"Date"').fetchall()
    finally:
        con.close()
    marks = {}
    for t, *values in panel:
        day = t.isoformat()[:10]
        if day not in by_month[day[:7]]:
            require(not any(v and math.isfinite(v) and v > 0 for v in values), 'unexpected non-session price')
            continue
        require(day not in marks, 'duplicate day')
        marks[day] = {s:D(str(v)) for s,v in zip(tickers,values,strict=True)
                      if v is not None and math.isfinite(v) and v>0}
    require(list(marks) == [d for dates in by_month.values() for d in dates], 'calendar gap')
    return by_month, marks, roster


def near(a, b, label):
    require(abs(D(a) - D(b)) < EPS, (label, str(a), str(b)))


def cents(x):
    return max(x + D('0.000000001'), ZERO).quantize(CENT, rounding=ROUND_FLOOR)


class Journal:
    """Gross settlement balances include locked cash. Transfers do not change total assets."""
    def __init__(self, rate):
        self.rate = D(rate)
        self.cash, self.locked = BUDGET, ZERO
        self.pending = defaultdict(D)
        self.units = defaultdict(D)
        self.basis = defaultdict(D)
        self.postings = defaultdict(D)
        self.fees = self.realized = self.paid = ZERO
        self.debit = self.proceeds = self.retired = ZERO
        self.buys = self.sales = self.closed = 0

    def free(self):
        return self.cash - self.locked

    def settle(self, day):
        require(all(d >= day for d in self.pending), 'overdue settlement')
        self.cash += self.pending.pop(day, ZERO)
        require(self.free() > -EPS, 'settlement overdraft')

    def buy(self, sym, units, gross, fee):
        near(fee, ONE + gross*self.rate, 'purchase fee')
        require(units > 0 and gross > 0 and self.free()+EPS >= gross+fee, 'unavailable purchase cash')
        self.debit += gross+fee
        self.cash -= gross+fee
        self.postings[sym] -= gross+fee
        self.basis[sym] += gross+fee
        self.units[sym] += units
        self.fees += fee
        self.buys += 1

    def sell(self, sym, units, gross, fee, day, due):
        near(fee, ONE + gross*self.rate, 'sale fee')
        require(day < due and gross > 0 and self.units[sym] > 0 and units > 0, 'sale sequence')
        held = self.units[sym]
        complete = abs(held-units)*(gross/units) < EPS
        require(units <= held or complete, 'oversold')
        removed = self.basis[sym] * (ONE if complete else units/held)
        if complete:
            del self.units[sym]
            del self.basis[sym]
            self.closed += 1
        else:
            self.units[sym] -= units
            self.basis[sym] -= removed
        self.proceeds += gross-fee
        self.postings[sym] += gross-fee
        self.retired += removed
        self.realized += gross-fee-removed
        self.pending[due] += gross-fee
        self.fees += fee
        self.sales += 1

    def reserve(self, amount):
        require(amount >= self.locked and self.cash+EPS >= amount and amount <= FLOOR, 'reserve changed')
        self.locked = amount

    def withdraw(self, amount):
        require(amount == cents(amount) and self.free()+EPS >= amount and ZERO <= amount <= GOAL,
                'unavailable or invalid payment')
        self.cash -= amount
        self.paid += amount

    def exposure(self, prices):
        require(self.units.keys() <= prices.keys(), 'unpriced holding')
        return {s:q*prices[s]*(ONE-self.rate)-ONE for s,q in self.units.items()}

    def total(self, prices):
        return self.cash + sum(self.pending.values(),ZERO) + sum(self.exposure(prices).values(),ZERO)

    def contributions(self, prices):
        result = self.postings.copy()
        for s, net in self.exposure(prices).items():
            result[s] += net
        near(sum(result.values(),ZERO), self.total(prices)+self.paid-BUDGET, 'ticker gains')
        return result

    def reconcile(self, prices):
        require(not self.pending and self.free() >= -EPS, 'month-end cash')
        near(self.cash, BUDGET+self.proceeds-self.debit-self.paid, 'conservation of settled cash')
        near(sum(self.basis.values(),ZERO), self.debit-self.retired, 'unretired costs')
        near(self.realized, self.proceeds-self.retired, 'profit after retired basis')
        open_gain = sum(self.exposure(prices).values(),ZERO) - sum(self.basis.values(),ZERO)
        near(self.realized+open_gain, self.total(prices)+self.paid-BUDGET, 'total economic gains')
        return open_gain
