"""Counterexamples against the lead's functions in memory. Uses only invented inputs."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import read, require, publish, PLAN, LEAD, HERE, BUY, CASES, synthetic_costs
from ceiling import DESIGN, STYLES, DAY
from datetime import date
from hashlib import sha256
from itertools import product
from collections import Counter
import json
import inspect
sys.path.insert(0,str(LEAD))
import switch as model

MON = date(2026,7,6)
CHECKED = Counter()

def trial(label, condition):
    require(condition,label)
    CHECKED[label]+=1

def make_books(older,recent):
    history = {}
    for day in range(-14,0):
        values = older if day==-14 else recent if day==-1 else (0,0,0)
        history[MON+day*DAY] = {'styles':{s:{'standard':x} for s,x in zip(STYLES,values,strict=True)}}
    return history

def first_best(values, floor=None):
    if None in values:
        return None
    score = sorted(values, reverse=True)[0]
    if floor is not None and score <= floor:
        return None
    return STYLES[values.index(score)]

def checks_week():
    for vals in product((None,-1,0,1),repeat=6):
        older,recent = vals[:3], vals[3:]
        choices = model.choose(make_books(older,recent),MON)['choices']
        expected = first_best(recent)
        floor,total = None,None
        if None not in vals:
            floor = first_best([min(a,b) for a,b in zip(older,recent,strict=True)],0)
            total = first_best([a+b for a,b in zip(older,recent,strict=True)])
        trial('weekly_signs_and_missing', choices['prior']==expected and choices['cautious']==floor
              and choices['pooled']==total and choices['matched_prior']==(expected if floor else None)
              and choices['matched_momentum']==('momentum' if floor else None))
    books = make_books((4,3,1),(1,3,12))
    base = model.choose(books,MON)
    trial('weaker_week_vs_winner',base['choices']['cautious']=='reversal' and
          base['choices']['prior']==base['choices']['pooled']=='pressure')
    for n in (-28,-15,0,1,6,7,9,14):
        books[MON+n*DAY] = {'styles':{s:{'standard':None if n%2 else -99_999_999} for s in STYLES}}
        trial('ignore_outside_dates',model.choose(books,MON)==base)
    books[MON-DAY]['styles']['reversal']['standard']=0
    trial('last_day_matters',model.choose(books,MON)['choices']['cautious']=='momentum')
    books[MON-14*DAY]['styles']['momentum']['standard']=-1
    trial('first_day_matters',model.choose(books,MON)['choices']['cautious']=='pressure')
    try:
        model.choose(books,MON+DAY)
    except ValueError:
        trial('non_monday',True)
    else:
        trial('non_monday',False)

def bar(op=100, close=100, q=10, take=1):
    return (op,max(op,close),min(op,close),close,q,1,take)

def checks_signal():
    begin = model.hour(MON,-25)
    end = model.hour(MON,-2)
    tape = {s:{t:bar() for t in range(begin,end+1)} for s in 'DCBA'}
    picks,n = model.rank(tape,MON)
    trial('alphabetical_ties',set(picks.values())=={'A'} and n==4)
    tape['A'][begin]=bar(120)
    tape['B'][end]=bar(100,121)
    tape['C'][begin]=bar(100,100,500,500)
    tape['D'][begin]=bar(100,100,2,2)
    picks,n = model.rank(tape,MON)
    trial('all_features_boundaries',tuple(picks[k] for k in STYLES)==('B','A','C'))
    for t in (begin-1,end+1,end+2,end+3,end+24):
        tape['D'][t]=bar(1,999999,999999,999999)
        trial('exclude_forbidden_hour',model.rank(tape,MON)==(picks,n))
    for t in range(begin,end+1):
        previous=tape['C'][t]
        tape['C'][t]=None
        r,q=model.rank(tape,MON)
        trial('incomplete_signal_window',q==3 and set(r.values())=={None})
        tape['C'][t]=previous
    first = model.hour(MON,1)
    last = model.hour(MON,22)
    offered = {'A':{k:bar(k-first+1) for k in range(first,last+1)}}
    trial('hour_1_to_22',model.offer(offered,MON,'A',None)=={'reason':'closed','entry':'1','exit':'22'})
    trial('repeat_before_pricing',model.offer({},MON,'A','A')=={'reason':'repeat'})
    trial('missing_signal',model.offer({},MON,None,None)=={'reason':'no_signal'})
    for t in range(first,last+1):
        original=offered['A'][t]
        offered['A'][t]=None
        event = model.offer(offered,MON,'A',None)
        if t==first:
            trial('missing_entry',event=={'reason':'no_entry'})
        else:
            trial('missing_during_position',event=={'reason':'unpriced','entry':'1','gap':model.stamp(t)})
        offered['A'][t]=original
    all_same = {s:{t:bar() for t in range(begin-24,last+24*2+1)} for s in 'ABCD'}
    recorded = model.observe(all_same,MON,MON+3*DAY)
    for r in recorded.values():
        trial('raw_repeat_even_after_skip',all(o['reason']=='repeat' and o['standard']==0 for o in r['styles'].values()))

def run_account(events, cost, amount=8_000_000):
    dates,records,weeks = [],{},{}
    for i,event in enumerate(events):
        t = MON + DAY*(6+i)
        dates.append(t)
        w = t-DAY*t.weekday()
        weeks[w] = {'choices':{'cautious':'reversal' if i else 'momentum'}} if w not in weeks else weeks[w]
        records[t] = {'styles':{s:dict(event) for s in STYLES}}
    orig = model.START
    try:
        model.START=amount
        return model.account('fictional','example',cost,'cautious',dates,records,weeks)
    finally:
        model.START=orig

def checks_account():
    normal = dict(symbol='A',reason='closed',entry='100',exit='100')
    gap = dict(symbol='B',reason='unpriced',entry='100',gap='2026-07-13T09:00Z')
    skip = dict(symbol='B',reason='no_entry')
    for cost,cases in synthetic_costs().items():
        for sale,expected in cases['sale_net_pairs']:
            gross,fee,net = model.settle(cases['entry'],sale,cost)
            trial('exact_settlement',net==expected and gross-fee==net)
        for delta in (-1,0,1):
            result,rows = run_account([normal],cost,cases['smallest_eligible_balance']+delta)
            trial('funding_boundary',result['sales']==int(delta>=0) and rows[0]['reason']==('funding' if delta<0 else 'closed'))
        result,rows = run_account([normal,normal,normal],cost)
        trial('single_purchase_and_cross_style_repeat',result['sales']==2 and
              [r['reason'] for r in rows]==['closed','account_repeat','closed'])
        result,rows = run_account([normal,skip,normal],cost)
        trial('skip_does_not_spend',rows[0]['settled']==rows[1]['settled'] and result['sales']==2)
        result,rows = run_account([normal,gap,normal,normal],cost)
        previous = 8_000_000+cases['sale_net_pairs'][0][1]
        held = previous-BUY-CASES[cost][1]
        trial('unresolved_funds',result['sales']==1 and result['purchases']==2 and
              result['net'] is None and result['ending'] is None and result['available']==held and
              result['unresolved']['after_sell_reserve']==held-CASES[cost][1] and
              result['booked']==previous-8_000_000 and result['without_best_sale'] is None)
        trial('halt_blocks_later_purchases', [r['reason'] for r in rows]==['closed','unpriced','halted','halted'] and
              all(r['available']==held and r['settled'] is None and r['net'] is None for r in rows[1:]))
        repaired,alt = run_account([normal,dict(normal,symbol='B',exit='130'),normal,normal],cost)
        trial('future_gap_preserves_purchase',alt[0]==rows[0] and alt[1]['symbol']==rows[1]['symbol'] and
              alt[1]['entry']==rows[1]['entry'] and repaired['sales']==3)

def verify():
    read(LEAD/'Plan.md',DESIGN)
    read(HERE/'Plan.md',PLAN)
    require(model.PLAN==DESIGN and model.STYLES==STYLES and model.TICKET==BUY and model.RATES==CASES)
    checks_week()
    checks_signal()
    checks_account()
    methods = ('rank','settle','offer','observe','week_net','choose','account')
    evidence = {'tests':dict(CHECKED),'total':sum(CHECKED.values()),'lead_plan':DESIGN,'plan':PLAN,
                'method':sha256(read(Path(__file__).resolve())).hexdigest(),
                'tested_functions':{name:sha256(inspect.getsource(getattr(model,name)).encode()).hexdigest()
                                    for name in methods},
                'support':sha256(read(HERE/'support.py')).hexdigest()}
    return evidence

if __name__=='__main__':
    audit=verify()
    print(publish('Challenge.json',audit))
    print(json.dumps(audit['tests'],sort_keys=True))
    print(audit['total'])
