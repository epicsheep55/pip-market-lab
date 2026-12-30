"""Reconstruct the source comparison from the sealed OHLC, without importing its simulator."""
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import CALENDAR, DAY, HERE, SYMBOLS, load, need, rows, sha, verify

START, STAKE = 8_000_000,620_000
WINDOWS = {'early':(date(2020,1,1),date(2023,12,31)), 'later':(date(2024,1,1),date(2026,11,30))}
COSTS = {'standard':(998,3100),'stress':(995,6200)}
RULES = {'Keep':5,'Reset':0,'Replace':3}
KEY = ('window','cost','mode','excluded')


def group(items):
    by = defaultdict(list)
    for r in items:
        by[tuple(r[k] for k in KEY)].append(r)
    return by


def reconcile(published, **fields):
    for k, expected in fields.items():
        need(str(expected)==str(published[k]),(k,published[k],expected,published))


def replay(key, bars, ledgers):
    window, cost, mode, excluded = key
    start, end = WINDOWS[window]
    days = [d for d in CALENDAR if start<=d<=end]
    opens = [d for d in days if d.weekday()==0 and d+6*DAY<=end]
    mult, fee = COSTS[cost]
    debit = STAKE+2*fee
    act = mode in RULES
    symbols = set(SYMBOLS)-{excluded}
    record, = ledgers['Accounts'][key]
    sales, denied, daily, decisions = (ledgers[name][key] for name in ('Sales','Declined','Daily','Decisions'))
    lots, tickets, positions = {}, [], []
    denials, denied_attempts = Counter(), set()
    eq, amounts = [], []
    annual = Counter({str(y):0 for y in range(start.year,end.year+1)})
    per_symbol = Counter()
    counts = Counter()
    cash = high = START
    best_dd = Fraction(0)
    peak_day = peak_for_dd = trough = start
    dd_peak = START
    def settled():
        return cash + sum(item[2]+2*fee for item in lots.values())
    def proceeds(lot, q):
        return lot[2]*q*mult**2 // (1_000_000*lot[1])
    def close(s, why, q):
        nonlocal cash
        old = lots.pop(s)
        enrolled, basis, size = old
        credit = proceeds(old,q)
        gross = size*q//basis-size
        net = credit-size-2*fee
        cash += credit
        amounts.append(net)
        annual[str(day.year)]+=net
        per_symbol[s]+=net
        counts.update(gross=gross,received=credit,wins=int(net>0),stops=int(why in ('gap','stop')),
                      low_gross=int(gross+size < (1 if s=='DOGE' else 5)*1_000_000))
        reconcile(sales[len(amounts)-1],ticker=s,entry=enrolled,exit=day,reason=why,stake=size,
                  gross=gross,net=net,cash=cash,costs=gross-net,fixed=2*fee,credit=credit,
                  realized=settled(),sequence=len(amounts),elapsed=(day-enrolled).days)
        positions.append((s,str(enrolled),str(day)))
    def enter(s):
        nonlocal cash
        size = STAKE*3 if mode=='BTC' else STAKE
        need(s not in lots and len(lots)<3, key)
        if act and min(cash,820_000,settled()//10)<debit:
            r = denied[len(denied_attempts)]
            reconcile(r, date=day,ticker=s,free=cash,settled=settled(),required=debit,limit=settled()//10)
            need(debit<=cash and 10*debit>settled(), 'denial cause')
            denials[str(day)] += 1
            denied_attempts.add((s,str(day)))
            return
        cash -= size+2*fee
        lots[s] = (day,bars[s][day][0],size)
        tickets.append((s,str(day)))
        counts['paid']+=size+2*fee
    for ix,day in enumerate(days):
        if act:
            removed = set()
            for s in sorted(lots):
                o = bars[s][day][0]
                if 20*o <= 17*lots[s][1]:
                    close(s,'gap',o)
                    removed.add(s)
            if day in opens:
                last = day-2*DAY
                score = {s:Fraction(bars[s][last][2],bars[s][last-28*DAY][2]) for s in symbols}
                positive = sorted((s for s in symbols if score[s]>1),key=lambda s:(-score[s],s))
                out = set(lots)-set(positive[:RULES[mode]])
                for s in sorted(out):
                    close(s,'reset' if mode=='Reset' else 'rank',bars[s][day][0])
                if mode!='Reset':
                    removed.update(out)
                if len(positive)>=6:
                    for s in positive[:3]:
                        if s not in lots and s not in removed and len(lots)<3:
                            enter(s)
                if not excluded:
                    reconcile(decisions[counts['decisions']],date=day,known_close=last,positive=len(positive),
                              top3=' '.join(positive[:3]),open_after=' '.join(sorted(lots)))
                    counts['decisions']+=1
        elif day == opens[0]:
            for s in {'Hold':['BTC','ETH','BNB'],'Cash':[],'BTC':['BTC']}[mode]:
                enter(s)
        counts['capacity'] = max(counts['capacity'],len(lots))
        counts['lot_days']+=len(lots)
        counts['held']+=int(bool(lots))
        if act:
            for s in sorted(lots):
                threshold = Fraction(17*lots[s][1],20)
                if bars[s][day][1]<=threshold:
                    close(s,'stop',threshold)
        if day==end:
            for s in sorted(lots):
                close(s,'end',bars[s][day][2])
        need(cash>=0 and settled()==START+counts['received']-counts['paid']+sum(z[2]+2*fee for z in lots.values()),
             'cash identity')
        mark = cash + sum(proceeds(lot,bars[s][day][2]) for s,lot in lots.items())
        eq.append((day,mark))
        if mark>=high:
            high,peak_day = mark,day
        counts['decline'] = max(counts['decline'],high-mark)
        dd = 1-Fraction(mark,high)
        if dd>best_dd:
            best_dd,dd_peak,peak_for_dd,trough = dd,high,peak_day,day
        if not excluded:
            reconcile(daily[ix],date=day,positions=len(lots),cash=cash,settled=settled(),equity=mark,
                      high=high,draw=high-mark)
    need(not lots and len(positions)==len(tickets)==len(sales) and len(denied)==len(denied_attempts)
         and len(daily)==(0 if excluded else len(days)) and len(decisions)==counts['decisions'], key)
    need(cash==START+sum(amounts)==START+counts['received']-counts['paid'], 'terminal cash')
    net = cash-START
    recovery = next((str(d) for d,v in eq if d>trough and v>=dd_peak),None) if best_dd else None
    reconcile(record,sales=len(tickets),wins=counts['wins'],gross=counts['gross'],final=cash,net=net,
              fees=counts['gross']-net,rejected=len(denied),missing=0,stops=counts['stops'],
              without_best=net-max(amounts,default=0),without_year=net-max(0,*annual.values()),
              max_positions=counts['capacity'],held_days=counts['held'],lot_days=counts['lot_days'],
              peak=high,worst_usd_micro=counts['decline'],drawdown_pct=round(float(best_dd*100),9),
              from_peak=peak_for_dd,trough=trough,recovery=recovery)
    need(record['per_year']==annual and record['per_asset']==per_symbol, key)
    if amounts:
        reconcile(record['best'],sequence=amounts.index(max(amounts))+1,net=max(amounts))
    else:
        need(record['best'] is None, key)
    entry_days = Counter(d for _,d in tickets)
    covered = None
    components = 0
    for _,a,b in sorted(positions,key=lambda lot:lot[1]):
        if covered is None or a>covered:
            components+=1
        covered = max(covered or b,b)
    summary = dict(sales=len(positions),final=cash,paid=counts['paid'],credited=counts['received'],
                   fees=counts['gross']-net,net=net,unpriced=0,days=len(days),weeks=len(opens),
                   trade_days=len(entry_days),same_day_sizes=dict(Counter(entry_days.values())),
                   inclusive_interval_clusters=components,attempts=len(tickets)+len(denied),
                   first_entry=tickets[0][1] if tickets else None,last_sale=positions[-1][2] if positions else None,
                   blocked_days=len(denials),blocked_positions=len(denied),blocked_day_sizes=dict(Counter(denials.values())),
                   first_blocked=denied[0] if denied else None,last_blocked=denied[-1]['date'] if denied else None,
                   gross_sales_below_snapshot_minimum=counts['low_gross'],without_best=record['without_best'],
                   without_year=record['without_year'],drawdown_pct=record['drawdown_pct'])
    return summary, set(positions), denied_attempts


def overlap(case_a,case_b):
    a,b = case_a[1],case_b[1]
    entry_a,entry_b = ({row[:2] for row in t} for t in (a,b))
    return dict(shared_entry_dates=len({r[1] for r in a}&{r[1] for r in b}),
                shared_entries=len(entry_a&entry_b),shared_intervals=len(a&b),
                approved_a_blocked_b=len(entry_a&case_b[2]),approved_b_blocked_a=len(entry_b&case_a[2]))


def main():
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    bars, sources = verify()
    ledgers = {'Accounts':group(load('Accounts.json'))}
    for name in ['Sales','Daily','Declined','Decisions']:
        ledgers[name]=group(rows(name+'.csv'))
    counts = {k:sum(map(len,table.values())) for k,table in ledgers.items()}
    originals = [(m,'') for m in ['Keep','Replace','Reset','Hold','BTC','Cash']]
    keys = [(w,c,m,x) for w in WINDOWS for c in COSTS for m,x in originals+[('Keep',s) for s in SYMBOLS]]
    need(all(set(g)<=set(keys) for g in ledgers.values()) and set(ledgers['Accounts'])==set(keys),'account keys')
    receipt = dict(utc_day='2026-12-28',source=sources,unit='millionths of a nominal US dollar',
                   verified_rows=counts,implementation={f:sha(HERE/f) for f in ['inputs.py','audit.py','Scope.md']})
    runs = {key:replay(key,bars,ledgers) for key in keys}
    for w,(lo,hi) in WINDOWS.items():
        calendar = [d for d in CALENDAR if lo<=d<=hi and d.weekday()==0 and d+6*DAY<=hi]
        used = sorted({d-lag*DAY for d in calendar for lag in (2,30) if d-lag*DAY<lo})
        result = dict(start=str(lo),end=str(hi),first_monday=str(calendar[0]),last_monday=str(calendar[-1]),
                      prior_window_signal_dates=list(map(str,used)),
                      fee_overlap=overlap(runs[w,'standard','Keep',''],runs[w,'stress','Keep','']))
        for c in COSTS:
            active = runs[w,c,'Keep','']
            by_mode = {m:runs[w,c,m,''][0] for m,_ in originals}
            by_mode['omitted_finals'] = {s:runs[w,c,'Keep',s][0]['final'] for s in SYMBOLS}
            by_mode['overlap_with_Keep'] = {m:overlap(active,runs[w,c,m,'']) for m,_ in originals[1:]}
            result[c] = by_mode
        receipt[w] = result
    data = (json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode()
    target = HERE/'Receipt.json'
    if not target.exists():
        with target.open('xb') as f:
            f.write(data)
    need(data==target.read_bytes(),'saved audit mismatch')
    print(counts,sha(target))


if __name__=='__main__':
    main()
