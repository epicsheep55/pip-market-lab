"""PIP-245. Adjusted-unit research ledger, USD, never sends orders."""
import csv
import datetime as dt
import hashlib
import io
import math
from collections import defaultdict
from pathlib import Path
from math import fsum

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / 'multi_asset'
HASH = {
    'Adjusted.csv': '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58',
    'results/Targets.csv': '41dd998e63966a6ff4919bbc06dafce543c42768fb93787878133347529de6be',
    'results/Months.csv': '2f82ec430d1dfe687d6a0dc44aab4047151c79c7cc25fdb2b6e972624a30545b'
}
START, LIMIT, GATE, EPS = 40000., 4000., 160000., 1.e-6
COSTS = dict(standard=(1., .0005, 0), stress=(1., .002, .002), lower=(.35, .0001, 0))
TARGETS = dict(cash={}, spy={'SPY':1.}, qqq={'QQQ':1.},
    fixed_ai={'SPY':.8, 'NVDA':.1, 'GOOGL':.1},
    fixed_no_nvda={'SPY':.8, 'GOOGL':.1}, blend=None)

def require(test, why):
    if not test:
        raise ValueError(why)

def digest(blob):
    return hashlib.sha256(blob).hexdigest()

def rows(name):
    blob = (ARCHIVE / name).read_bytes()
    require(digest(blob) == HASH[name], 'changed source '+name)
    return csv.DictReader(io.StringIO(blob.decode('ascii')))

def history():
    source = rows('Adjusted.csv')
    columns = source.fieldnames
    require(columns[0]=='Date' and columns[1:]==sorted(set(columns[1:])) and len(columns)==25, 'columns')
    blocks = defaultdict(list)
    date = ''
    for count, raw in enumerate(source, start=1):
        day = raw.pop('Date')
        require(date < day == dt.date.fromisoformat(day).isoformat(), 'dates')
        date = day
        prices = {s:float(p) for s,p in raw.items()}
        require(all(x>0 and math.isfinite(x) for x in prices.values()), 'missing price')
        if '2016-01' <= day[:7] <= '2026-06':
            blocks[day[:7]].append((day,prices))
    require(count==2902 and date=='2026-07-17' and len(blocks)==126
            and all(len(b)>15 for b in blocks.values()), 'unpriced dates')
    blend = defaultdict(dict)
    for rec in rows('results/Targets.csv'):
        if rec['strategy']=='blend':
            w,s = blend[rec['month']],rec['symbol']
            require(s in columns[1:] and s not in w, 'duplicate or unknown')
            w[s] = float(rec['weight'])
    require(set(blend)<=set(blocks), 'target span')
    for month in blocks:
        require(all(0<v<=1 for v in blend[month].values()) and
                fsum(blend[month].values())<=1+1e-12, 'bad weight')
    return blocks,blend

def cents(positive):
    return max(0,math.floor(positive*100 + 1.e-7))/100

class Account:
    def __init__(self, cost, mode):
        self.f, self.r, self.h = COSTS[cost]
        self.B = (1+self.h)*(1+self.r)
        self.S = (1-self.h)*(1-self.r)
        self.cash, self.pending, self.realized, self.distributed = START, 0., 0., 0.
        self.units, self.basis = {}, {}
        self.mode, self.trigger = mode, ''
        self.threshold = START if mode=='immediate' else 80000.
        self.orders = []

    def market(self,p):
        return fsum(q*p[s] for s,q in self.units.items())

    def value(self,p):
        return self.cash+self.pending+self.S*self.market(p)-self.f*len(self.units)

    def order(self,day,settle,symbol,side,v,retired=0.):
        sign = 1 if side=='buy' else -1
        fee = self.f+v*(1+sign*self.h)*self.r
        slip = v*self.h
        change = -sign*v-fee-slip
        profit = change-retired if side=='sell' else 0.
        self.orders.append(dict(date=day,settled=settle,symbol=symbol,side=side,
            marked=v,fee=fee,slippage=slip,cash_flow=change,retired=retired,profit=profit,
            closure=int(side=='sell' and symbol not in self.units)))
        return change

    def raise_cash(self,day,settle,p,w,R):
        require(self.pending==0, 'overlapping pending')
        pool = self.cash+self.market(p)-R
        values = {s:self.units[s]*p[s] for s in sorted(self.units)}
        sells = {}
        for s,v in values.items():
            excess = v-w.get(s,0.)*pool
            if not w.get(s) or excess>=25:
                sells[s] = min(v,excess)
        C = self.cash+fsum(self.S*v-self.f for v in sells.values())
        for s in sorted(values,key=lambda k:(k not in sells,sells.get(k,0)-values[k],k)):
            if C>=R-EPS:
                break
            left = values[s]-sells.get(s,0.)
            if left<=EPS:
                continue
            minimum,fee = (0.,0.) if s in sells else (25.,self.f)
            add = min(left,max(minimum,(R-C+fee)/self.S))
            sells[s] = sells.get(s,0.)+add
            C += self.S*add-fee
        for s in sorted(sells):
            v = sells[s]
            if values[s]-v<=EPS:
                v = values[s]
                del self.units[s]
                retired = self.basis.pop(s)
            else:
                require(v>=25,'tiny sale')
                retired = self.basis[s]*v/values[s]
                self.basis[s] -= retired
                self.units[s] = (values[s]-v)/p[s]
            flow = self.order(day,settle,s,'sell',v,retired)
            self.pending += flow
            self.realized += flow-retired
        require(self.cash+self.pending>=-EPS,'unfunded sales')
        return bool(sells)

    def buy(self,day,p,w,R):
        require(self.pending==0,'unsettled purchase')
        cash = max(0,self.cash-R)
        invest = cash+self.market(p)
        wanted = {s:w[s]*invest-self.units.get(s,0.)*p[s] for s in sorted(w)}
        tickets = {s:v for s,v in wanted.items() if v>=25}
        if not tickets or cash<=self.f*len(tickets):
            return
        scale = min(1.,(cash-self.f*len(tickets))/(self.B*fsum(tickets.values())))
        for s,demand in tickets.items():
            v = demand*scale
            self.units[s] = self.units.get(s,0.)+v/p[s]
            flow = self.order(day,day,s,'buy',v)
            self.cash += flow
            self.basis[s] = self.basis.get(s,0.)-flow
        require(self.cash>=-EPS, 'overspent')
        if abs(self.cash)<1.e-9:
            self.cash=0.

    def month(self,block,w,opening,track):
        eligible = self.mode=='immediate' or bool(self.trigger)
        R = min(LIMIT,cents(opening-self.threshold)) if eligible else 0.
        initial = len(self.orders)
        day,p = block[0]
        sold = self.raise_cash(day,block[3][0],p,w,R)
        paid = 0.
        for i,(date,prices) in enumerate(block):
            if i==3:
                self.cash += self.pending
                self.pending = 0.
            if i==(3 if sold else 0):
                self.buy(date,prices,w,R)
            if i==3 and R>0:
                paid = cents(min(R,self.cash,self.value(prices)-self.threshold))
                self.cash -= paid
                self.distributed += paid
                require(not paid or self.value(prices)>=self.threshold-EPS,'unsafe withdrawal')
            n = self.value(prices)
            require(self.cash>=-EPS and n>=-EPS and math.isfinite(n), 'cash or value')
            track.append((date,n,n+self.distributed,eligible))
        if self.mode=='delayed' and not self.trigger and n>=GATE:
            self.trigger=date
        gross = self.market(prices)
        reserve = gross*(1-self.S)+self.f*len(self.units)
        basis = fsum(self.basis.values())
        open_gain = gross-reserve-basis
        require(abs(n+self.distributed-START-self.realized-open_gain)<EPS,'profit mismatch')
        log = self.orders[initial:]
        return dict(month=day[:7],opening=opening,closing=n,gain=n+paid-opening,eligible=int(eligible),
            request=R,paid=paid,pay_date=block[3][0] if paid else '',cash=self.cash,
            realized=self.realized,open_gain=open_gain,basis=basis,reserve=reserve,positions=len(self.units),
            fees=fsum(t['fee'] for t in log),slippage=fsum(t['slippage'] for t in log),
            turnover=fsum(t['marked'] for t in log),buys=sum(t['side']=='buy' for t in log),
            sales=sum(t['side']=='sell' for t in log),closures=sum(t['closure'] for t in log))
