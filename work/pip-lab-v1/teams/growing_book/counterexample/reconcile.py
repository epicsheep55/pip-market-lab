"""Reconcile the independently timed positions, cash and missing-calendar cases to PIP-195."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from calendar_check import *
import csv
from collections import defaultdict

LEADER='39b82412f7a772bcc2426010a7119276cd0bee3e1d571bfc2490bbe755f8ef55'
FIXTURES='67453b14baa18191c7ac9924e0943a140ea4c8b73f7b7fa4f7874e7ae26cc900'
GRID='ef0284a3c9c978a3e60e833146449e5d51d1835c573d4317b13a358610e7fa76'

def as_int(value):
    return int(value) if value!='' else None

def account(r):
    return '/'.join(r[k] for k in ('group','phase','policy','sizing','cost'))

def grids(a,review,opportunities):
    g,p,policy,mode,case=account(review[0]).split('/')
    fee=TERMS[case][1]
    first=month_start(min(a['roles']))
    end=month_start(move(max(a['roles']),1))
    owned=a['holdings']
    missing=a['missing']
    unavailable=month_start(a['source_missing']) if a['source_missing'] else None
    calendar={i:{q['decision']:q for q in opportunities[g,p,i]} for i in ROLES}
    gaps={i:e['observed'] for i in ROLES for e in opportunities[g,p,i] if e['kind']=='unpriced'}
    declared=Counter()
    for t,r in zip(range(first,end,6*H),review,strict=True):
        m=month(t)
        role=a['roles'][m] or 0
        require(int(r['decision'])==t and r['month']==m and int(r['role'])==role)
        e=calendar.get(role,{}).get(t)
        require(int(r['scheduled'])==int(e is not None) and r['symbol']==(e['symbol'] if e else ''))
        current=[item for item in owned if item['decision']<t and (item['exit'] is None or item['exit']>=t)]
        require(len(current)<=1 and as_int(r['held_role'])==(current[0]['role'] if current else None))
        gone=(missing and missing['hour']<t) or (unavailable and t>unavailable)
        booked=START+sum(o['net'] for o in owned if o['exit'] is not None and o['exit']<t)
        free=booked-sum(o['request']+fee for o in current)
        require(as_int(r['prior_settled'])==(None if gone else booked))
        require(as_int(r['free_before'])==(None if gone else free))
        source_absent=role in gaps and gaps[role]<t
        require(int(r['source_unavailable'])==int(source_absent))
        request=None
        if gone:
            action='halted'
        elif not role:
            action='cash'
        elif current:
            action='overlap' if e else 'occupied'
        elif source_absent:
            action='censored'
        elif not e:
            action='no_start'
        else:
            request=requested(booked,mode)
            if request<420_000:
                action='minimum'
            elif request+2*fee>min(free,booked//10):
                action='limit'
            elif e['kind']=='no_entry':
                action='no_entry'
            else:
                action='bought'
        require(r['action']==action and as_int(r['request'])==request,'review state')
        declared[action]+=1
    return declared

def compare():
    seals=json.loads(read(LEAD/'Computed.json',LEADER))
    frozen=json.loads(read(LEAD/'Freeze.json',seals['freeze']))
    require(frozen['method']==fingerprint(LEAD/'portfolio.py'))
    require((frozen['plan'],frozen['coverage'],frozen['calendars'])==(DESIGN,COVERAGE,CALENDAR))
    inputs={k:read(LEAD/k,v) for k,v in seals['files'].items()}
    known=json.loads(read(HERE/'Availability.json',AVAIL))
    clock=json.loads(read(HERE/'Clock.json',CLOCK))
    grid=json.loads(read(HERE/'CalendarCheck.json',GRID))
    fixtures=json.loads(read(HERE/'Fixtures.json',FIXTURES))
    require(known['clock']==CLOCK and fixtures['design']==DESIGN)
    proto,inventory,opportunities=load(DESIGN)
    counts=Counter()
    labels=json.loads(inputs['Choices.json'])
    gaps={}
    for k,d in clock['months'].items():
        for m,obj in d.items():
            require(labels[k][m]==(obj['choices']['strict'] or 0))
            counts['choices']+=1
            absent=[int(i) for i,v in obj['scores']['strict'].items() if v is None]
            cancellations=[int(i) for i,row in obj['boundary_details'].items() if row['canceled']]
            if absent or cancellations:
                gaps[k+'/'+m]=dict(unavailable=sorted(absent),cancellations=sorted(cancellations),choice=labels[k][m])
    for r in csv.DictReader(inputs['Scores.csv'].decode().splitlines()):
        key=r['group']+'/'+r['phase']
        i=int(r['role'])
        item=clock['months'][key][r['month']]
        require(as_int(r['score'])==item['scores']['strict'][r['role']])
        require(int(r['chosen'])==int(i==item['choices']['strict']) and r['source_phase']==item['phase'])
        require(r['prior_month']==move(r['month'],-1))
        start,end=month_start(r['prior_month']),month_start(r['month'])
        rows=opportunities[r['group'],r['source_phase'],i]
        seen=[e for e in rows if start<=e['observed']<end-H and e['net'] is not None]
        require(int(r['known_net'])==sum(e['net'] for e in seen) and int(r['closed'])==len(seen))
        require(int(r['pending'])==sum(e['decision']<end<=e['observed']+H for e in rows))
        require(int(r['boundary'])==sum(e['observed']+H==end for e in rows))
        require(int(r['no_entry'])==sum(e['kind']=='no_entry' and start<=e['observed']<end-H for e in rows))
        require(as_int(r['latest_known'])==max([e['observed']+H for e in seen],default=None))
        require(int(r['earlier_opens'])==sum(e['decision']<start for e in seen))
        known_gap=next((e['observed'] for e in rows if e['observed']+H<end and e['kind']=='unpriced'),None)
        require(as_int(r['gap'])==known_gap)
        counts['scores']+=1
    controls=json.loads(inputs['Controls.json'])
    for k,c in controls.items():
        g,phase,case=k.split('/')
        z=inventory[f'{g}/01/{phase}']
        require(c['cash']==START and c['stake']==620_000)
        require(c['entry']==z['start']+H and c['exit']==z['end']-H)
        require(c['sol_net']==z['sol'][case] and c['sol_final']==c['sol_net']+START)
        counts['cash_and_sol_controls']+=1
    by_acct=defaultdict(lambda:defaultdict(list))
    for f in ('Reviews','Positions','Months'):
        for r in csv.DictReader(inputs[f+'.csv'].decode().splitlines()):
            by_acct[account(r)][f].append(r)
    orders=set()
    for lead in json.loads(inputs['Accounts.json']):
        name=account(lead)
        a=known['accounts'][name]
        original=by_acct[name]
        fee=TERMS[lead['cost']][1]
        desired={'ending':'final','net':'net','booked':'booked','draw':'drawdown',
                 'prefix_after_reserve':'outside_after_reserve','sales':'sales','buys':'purchases',
                 'min_ticket':'stake_min','max_ticket':'stake_max','starts':'scheduled'}
        for x,y in desired.items():
            require(a[x]==lead[y],name+' '+x)
        require(lead['exposed_hours']==grid['grid'][name]['held_price_hours'])
        require(lead['cross_month_sales']==a['turnover'].get('held_across_month',0))
        require(lead['available']==a['prefix_after_reserve']+fee*int(bool(a['missing'])))
        if a['missing']:
            require(lead['unresolved']['kind']=='open_position' and lead['unresolved']['time']==a['missing']['hour'])
            counts['unknown_open']+=1
        elif a['source_missing']:
            require(lead['unresolved']['kind']=='source_censored' and
                    lead['unresolved']['time']==grid['censor'][name]['first_missing'])
            counts['unknown_source']+=1
        else:
            require(lead['complete'] and lead['unresolved'] is None)
            counts['complete']+=1
        for q,s in zip(original['Positions'],a['holdings'],strict=True):
            require(q['symbol']==s['symbol'] and q['kind']==s['kind'])
            for key in ('decision','entry','observed','credit','role','net'):
                require(as_int(q[key])==s[key])
            require(int(q['stake'])==s['request'] and int(q['settled_before'])==s['pre'])
            require(int(q['debit'])==s['request']+fee and int(q['available_open'])==s['pre']-s['request']-fee)
            if s['net'] is not None:
                require(int(q['settled_after'])==s['pre']+s['net'] and int(q['receipt'])==s['credit']-fee)
                counts['closed']+=1
            else:
                require(not q['settled_after'] and not q['receipt'])
            counts['purchases']+=1
            orders.add((lead['group'],lead['phase'],s['decision'],s['symbol']))
        for q in original['Months']:
            require(as_int(q['net'])==a['months'][q['month']])
            counts['account_months']+=1
        actions=grids(a,original['Reviews'],opportunities)
        require(dict(actions)==lead['actions'])
        counts['six_hour_reviews']+=sum(actions.values())
        counts['account_cases']+=1
    require(counts['choices']==24 and counts['scores']==288 and counts['account_cases']==72)
    details=json.loads(inputs['Tests.json'])
    require(not details['passed'] and counts['closed']==details['closed'] and counts['purchases']==details['positions'])
    return dict(method=fingerprint(HERE/'reconcile.py'),lead=LEADER,fixtures=FIXTURES,
                grid=GRID,clock=CLOCK,availability=AVAIL,counts=dict(counts),test_count=fixtures['total'],
                unavailable_and_canceled=gaps,distinct_basket_period_time_symbol_keys=len(orders))

if __name__=='__main__':
    obj=compare()
    print(write('Agreement.json',obj))
    print(obj)
