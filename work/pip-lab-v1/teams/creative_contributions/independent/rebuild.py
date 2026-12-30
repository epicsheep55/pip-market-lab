"""Independent PIP-271 reconstruction. Python 3.12. Reads only local pinned inputs."""
from collections import defaultdict
import csv
from decimal import Decimal as D, getcontext, ROUND_FLOOR
from hashlib import sha256
import io
import itertools
import json
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12)
getcontext().prec = 39
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
FILES = {
    'teams/creative_contributions/Plan.md': 'ac899794a8c1d0d030ec11fcbfd9851b981be2185818bb06bec953118129cf92',
    'multi_asset/Adjusted.csv': '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58',
    'multi_asset/results/Targets.csv': '41dd998e63966a6ff4919bbc06dafce543c42768fb93787878133347529de6be',
    'adaptive_panel/Weights.csv': '20c9a28ba2f950dec3001db95ec2eb8548713bfcfc64699b00e9df5d82709f37'
}
Z = D(0)
ONE = D(1)
BUDGET = D(40000)
GOAL = D(4000)
FLOOR = D('0.01')
EPS = D('1e-23')
INCOMES = (0,250,500,1000,2000)
COST = {'standard':D('0.0005'), 'stress':D('0.002')}
FIRST = ('blend', 'spy', 'qqq', 'cash', 'skip_ai_growth')
ALL = FIRST + ('leader','exclude')

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def source(path):
    data = (BASE/path).read_bytes()
    assert sha256(data).hexdigest() == FILES[path], path
    return csv.DictReader(io.StringIO(data.decode('ascii')))

def load():
    assert digest(BASE/'teams/creative_contributions/Plan.md') == FILES['teams/creative_contributions/Plan.md']
    sessions = defaultdict(list)
    prior = ''
    for row in source('multi_asset/Adjusted.csv'):
        day = row.pop('Date')
        assert prior < day
        prior = day
        if '2016-01' <= day[:7] <= '2026-06':
            p = {s:D(v) for s,v in row.items()}
            assert len(p)==24 and all(v.is_finite() and v>0 for v in p.values())
            sessions[day[:7]].append(p)
    assert len(sessions)==126 and all(len(days)>15 for days in sessions.values())
    periods = defaultdict(dict)
    seen = set()
    for path in ('multi_asset/results/Targets.csv','adaptive_panel/Weights.csv'):
        for row in source(path):
            name, ym, sym = row['strategy'], row['month'], row['symbol']
            if name not in ALL:
                continue
            assert (name, ym, sym) not in seen
            seen.add((name, ym, sym))
            if sym == 'CASH':
                continue
            value = D(row['weight'])
            assert 0 < value <= 1 and sym in sessions[ym][0]
            periods[name,ym][sym] = value
    for ym in sessions:
        for method in (ALL if ym>='2017-01' else FIRST):
            if method in ('leader','exclude'):
                assert (method,ym,'CASH') in seen
            elif method != 'cash':
                assert periods[method,ym]
            assert sum(periods[method,ym].values()) < D('1.000000000001')
    return sessions, periods

def value_at(book, old, new):
    return {sym:money*new[sym]/old[sym] for sym,money in book.items()}

def payout(assets, floor, need):
    return max(Z,min(need,assets-floor)).quantize(FLOOR,rounding=ROUND_FLOOR)

def history(days, weights, start, method, cost, income, mode):
    rate = COST[cost]
    wallet = principal = prior_end = BUDGET
    holdings = {}
    previous_close = {}
    delayed = False
    earnings = reserved = waiting = available = fees = deficit = Z
    buys = sells = closes = full = settled = lost = financed = 0
    total = [Z]
    first_48 = first_4 = average_4 = None
    dates = [x for x in days if x >= start]
    for n, ym in enumerate(dates, 1):
        current = days[ym]
        one, four, last = current[0], current[3], current[-1]
        target = weights[method,ym]
        holdings = value_at(holdings, previous_close, one)
        gross_assets = wallet + sum(holdings.values())
        # Liquidate zero targets even if below the small-order cutoff.
        for s, money in tuple(holdings.items()):
            excess = money - target.get(s,Z)*gross_assets
            if s in target and excess < 25:
                continue
            wallet += excess*(1-rate) - ONE
            fees += ONE + excess*rate
            sells += 1
            delayed = True
            if s not in target:
                del holdings[s]
                closes += 1
            else:
                holdings[s] -= excess
        assert wallet > -EPS
        at_buy = four if delayed else one
        delayed = False
        holdings = value_at(holdings,one,at_buy)
        gross_assets = wallet + sum(holdings.values())
        wants = {s:gross_assets*w-holdings.get(s,Z) for s,w in target.items()}
        wants = {s:v for s,v in wants.items() if v>=25}
        if wants and wallet>len(wants):
            share = min(ONE,(wallet-len(wants))/((ONE+rate)*sum(wants.values())))
            for s, v in wants.items():
                amount = v*share
                holdings[s] = holdings.get(s,Z) + amount
                wallet -= amount*(1+rate)+ONE
                fees += ONE+amount*rate
                buys += 1
        assert wallet > -EPS
        if abs(wallet)<EPS:
            wallet = Z
        holdings = value_at(holdings,at_buy,last)
        previous_close = last
        liquidation = wallet + sum(holdings.values())*(1-rate)-len(holdings)
        gain = liquidation-prior_end
        total.append(total[-1]+gain)
        if n>=12 and total[n]-total[n-12]>=48000 and first_48 is None:
            first_48 = ym
        if gain>=4000 and first_4 is None:
            first_4 = ym
        if total[n]>=GOAL*n and average_4 is None:
            average_4 = ym
        lost += int(gain < -EPS)
        spending = mode!='retain' and n>60
        if spending or n==len(dates):
            delayed = bool(holdings)
            fees += sum(holdings.values())*rate + len(holdings)
            sells += len(holdings)
            closes += len(holdings)
            wallet = liquidation
            holdings = {}
        if spending:
            take_home = 0 if mode=='interruption' and n<=66 else income
            earnings += take_home
            draw = payout(wallet, principal, GOAL-take_home)
            wallet -= draw
            assert draw==0 or wallet>=principal
            reserved += draw
            full += int(draw+take_home >= GOAL)
            settled += int(waiting+take_home >= GOAL)
            available += waiting+take_home
            deficit += max(Z,GOAL-(waiting+take_home))
            financed += int(draw>0 and gain<0)
            waiting = draw
            prior_end = wallet
        else:
            wallet += income
            principal += income
            prior_end = liquidation + income
        assert abs(prior_end+reserved-principal-total[n])<EPS
    assert not holdings and available+waiting==earnings+reserved
    if method=='cash':
        assert total[-1]==reserved==fees==0
    return dict(start=start,strategy=method,cost=cost,contribution=income,mode=mode,
                principal=principal,final_cash=wallet,gain=total[-1],first_48k=first_48,
                first_4k=first_4,average_4k=average_4,allocated=reserved,full_allocations=full,
                full_available=settled,external_spent=earnings,available=available,pending=waiting,
                available_gap=deficit,fees=fees,buys=buys,sales=sells,closures=closes,
                loss_months=lost,allocations_in_loss_months=financed,
                gain12=total[12],gain16=total[16],phase_gain=total[-1]-total[60] if mode!='retain' else Z)

def test_sequence(start, paid_in, rate, take_home, bad_month):
    capital = start
    full = 0
    distributed = Z
    first_short = None
    for i in range(1,121):
        growth = capital * (D('-0.30') if bad_month==i else rate)
        capital += growth
        draw = payout(capital,paid_in,GOAL-take_home)
        if i==1:
            first_draw = draw
        full += int(draw+take_home>=GOAL)
        if draw+take_home < GOAL and first_short is None:
            first_short = i
        capital -= draw
        distributed += draw
    return dict(first_allocation=first_draw,full=full,first_short=first_short,final_cash=capital,
                shortfall=(GOAL-take_home)*120-distributed,allocated=distributed)

def smooth(annual, income):
    q = (1+D(annual)/100)**(ONE/12)
    r = q-1
    def annuity(t):
        if not r:
            return BUDGET+income*t
        return BUDGET*(q**t)+income*((q**t)-1)/r
    def hit(test):
        return next((t for t in range(1,721) if test(t)),None)
    first = hit(lambda t: t>=12 and annuity(t)-annuity(t-12)-12*income>=48000)
    hybrid = hit(lambda t: annuity(t)*r >= GOAL-income)
    pure = hit(lambda t: annuity(t)*r >= GOAL)
    result = dict(annual_pct=annual,contribution=income,first_48k=first,hybrid_month=hybrid,pure_month=pure)
    for key,time in (('hybrid',hybrid),('pure',pure),('rolling',first)):
        result[key+'_capital'] = annuity(time) if time else None
        result[key+'_principal'] = BUDGET+time*income if time else None
        result[key+'_gain'] = annuity(time)-BUDGET-time*income if time else None
    if hybrid:
        for prefix,time in (('normal_',0),('shock_',1),('late_',120)):
            outcome = test_sequence(annuity(hybrid), BUDGET+income*hybrid, r, income, time)
            result.update({prefix+k:v for k,v in outcome.items()})
    return result

def write(name, rows):
    cols = list(dict.fromkeys(k for row in rows for k in row))
    with (HERE/name).open('w',encoding='ascii',newline='') as f:
        writer = csv.DictWriter(f, fieldnames=cols,lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

if __name__=='__main__':
    sessions, targets = load()
    cases = [history(sessions,targets,b,m,c,x,a)
             for b in ('2016-01','2017-01','2021-01')
             for m,c,x,a in itertools.product(FIRST if b=='2016-01' else ALL, COST, INCOMES,
                                             ('retain','hybrid','interruption'))]
    rates = [smooth(r,d) for r,d in itertools.product((0,4,6,8),INCOMES)]
    assert len(cases)==570 and len(rates)==20
    write('Rebuilt.csv',cases)
    write('Clocks.csv',rates)
    receipt = {'sources':FILES, 'history_count':len(cases),'smooth_count':len(rates),
               'files':{p:digest(HERE/p) for p in ('Method.md','rebuild.py','Rebuilt.csv','Clocks.csv')}}
    (HERE/'Rebuilt.json').write_text(json.dumps(receipt,indent=2)+'\n', encoding='ascii')
