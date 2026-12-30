"""Synthetic pricing and cash tests of the frozen research-only policy."""
import sys
import importlib.util
import json
from decimal import Decimal as D
from pathlib import Path
from collections import Counter
from itertools import product

HERE=Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated
assert sys.dont_write_bytecode and __debug__
spec=importlib.util.spec_from_file_location('pool_policy_under_review',HERE.parent/'policy.py')
s=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=s
spec.loader.exec_module(s)
opening=json.loads((HERE/'Opening.json').read_bytes())


def money(v):
    n=D(str(v))*10**6
    assert int(n)==n
    return int(n)


def show(n):
    return format(D(n)/10**6,'.6f')


def item(j,spot,net,at=0):
    return s.Exit(j*60+at,spot,1,net+charge,charge)


def neutral():
    return [None]+[item(j,money('.70'),money('.60')) for j in range(1,16)]


def assert_unknown(row,status):
    assert row['status']==status and row['recovered'] is None and row['change'] is None


count=Counter()
illustrations={}
for period,mark in [('early',money('104.22')),('late',money('105.28'))]:
    adm=opening['profiles'][period]['admission']
    cond=opening['profiles'][period]['conditional']
    answer=s.admission(mark)
    for q,tag in [('minimum','minimum_required'),('prior_profile','profile_required'),('ticket','ticket_required')]:
        assert money(adm['checks'][q]['required_usd'])==answer[tag]
    assert money(adm['minimum_immediate_reverse_usd'])==answer['minimum_immediate_receipt']
    assert not answer['minimum_fits'] and not answer['ticket_fits']
    assert {k for k,v in answer['stop_possible'].items() if v}=={'reuse'}
    charge=money(cond['network_each_usd'])
    count['historical_admission_profiles']+=1
    # Absent ranks leave no purchase or deposit. A later rank pays for one bridge.
    for combo in product(('absent','small','extended'),repeat=3):
        for setup in ('new','reuse'):
            need=True
            rows=[]
            purchases=[]
            for k,name in enumerate(combo,1):
                if name=='absent':
                    rows.append(dict(rank=k,status='no_entry'))
                    continue
                cost=s.fill_cost(name=='extended',mark,need,setup)
                expected=cond['hypothetical_triples'][name if setup=='new' else 'reuse']
                key='first' if need else 'other'
                assert money(expected[key+'_debit_usd'])==cost['paid']
                assert money(expected[key+'_reserve_usd'])==cost['reserved']
                assert money(cond['shared_once_usd'])*(setup=='new' and need)==cost['bridge']
                need=False
                purchase=dict(rank=k,**cost,**s.follow(cost['paid'],neutral(),'strict','clock'))
                purchases.append(purchase)
                rows.append(purchase)
            totals=s.ledger(rows,0)
            assert totals['terminal']==money(8)+sum(money('.60')-q['paid'] for q in purchases)
            assert totals['complete']==(len(purchases)==3)
            assert totals['entries']==len(purchases)
            assert totals['before_deposits']==len(purchases)*(money('.60')-money('.62')-charge)
            count['setup_and_decline_patterns']+=1
    # An identical market path can trigger a stop only for the shared-cost bearer.
    same=neutral()
    same[1]=item(1,money('.62'),money('.60'))
    shared=s.fill_cost(True,mark,True,'new')
    other=s.fill_cost(True,mark,False,'new')
    assert s.follow(shared['paid'],same,'strict','clock')['reason']=='stop'
    assert s.follow(other['paid'],same,'strict','clock')['reason']=='deadline'
    count['identical_market_distinct_stop']+=1
    basis=s.fill_cost(False,mark,False,'reuse')['paid']
    for j in range(1,14):
        for rule in ('clock','separate'):
            # Stop equality is inclusive. Use an exact fraction around the boundary.
            for deviation in (-1,0,1):
                checks=neutral()
                checks[j]=s.Exit(60*j,85*basis+deviation,100,basis+charge,charge)
                want='stop' if deviation<=0 else 'deadline'
                assert s.follow(basis,checks,'strict',rule)['reason']==want
                count['stop_boundaries']+=1
            for deviation in (-1,0,1):
                checks=neutral()
                checks[j]=item(j,money('.70'),basis+deviation)
                want='profit' if rule=='separate' and deviation>0 else 'deadline'
                assert s.follow(basis,checks,'strict',rule)['reason']==want
                count['profit_boundaries']+=1
            # Contradictory synthetic observations test priority only.
            checks=neutral()
            checks[j]=item(j,money('.40'),basis+1)
            assert s.follow(basis,checks,'strict',rule)['reason']=='stop'
            count['stop_priority']+=1
            checks=neutral()
            checks[j]='unavailable'
            assert_unknown(s.follow(basis,checks,'strict',rule),'unresolved_check')
            alt=s.follow(basis,checks,'observed',rule)
            assert alt['gaps']=={'unavailable':1} and alt['reason']=='deadline'
            count['gap_before_decision']+=1
            for mode in ('strict','observed'):
                checks=neutral()
                checks[j]=item(j,money('.40'),money('.39'))
                checks[j+1]='unavailable'
                assert s.follow(basis,checks,mode,rule)['due']==j+2
                checks[j+2]='blocked'
                assert_unknown(s.follow(basis,checks,mode,rule),'unresolved_sale')
                count['gap_inside_delay_or_at_sale']+=1
        # Positive by one millionth of a dollar. A later reversal must still sell.
        checks=neutral()
        checks[j]=item(j,money('.70'),basis+1,59)
        checks[j+1]=item(j+1,money('.42'),money('.40'))
        checks[j+2]=item(j+2,money('.51'),money('.50'))
        out=s.follow(basis,checks,'strict','separate')
        assert out['reason']=='profit' and out['signal_change']==1
        assert out['due']==j+2 and out['change']==money('.50')-basis
        assert out['change']<0 and out['recovered']==money('.50')
        count['fading_gains']+=1
    checks=neutral()
    checks[14]='blocked'
    assert s.follow(basis,checks,'strict','separate')['due']==15
    checks[15]='unavailable'
    for mode in ('strict','observed'):
        assert_unknown(s.follow(basis,checks,mode,'separate'),'unresolved_sale')
        count['deadline_missing']+=1
    illustrations[period]={'profit_signal_usd':show(1),'delayed_change_usd':show(money('.50')-basis)}

# Exhaust the 60 by 60 integer-second grid at every allowable signal window,
# using the late fee throughout this timing-only check.
delays=set()
for j in range(1,14):
    checks=neutral()
    for a,b in product(range(60),repeat=2):
        checks[j]=item(j,money('.70'),basis+1,a)
        checks[j+2]=item(j+2,money('.51'),money('.50'),b)
        answer=s.follow(basis,checks,'strict','separate')
        assert answer['due']==j+2 and answer['change']==money('.50')-basis
        delays.add(120+b-a)
        count['delay_grid']+=1
assert delays==set(range(61,180))

# One shared $8 balance with three independent signals. The last trigger has no
# timing advantage. A failed committed sale makes the whole result unknown.
cases=[]
for rule in ('clock','separate'):
    rows=[]
    for r,j in enumerate((1,5,13),1):
        cost=s.fill_cost(True,mark,r==1,'new')
        checks=neutral()
        checks[j]=item(j,money('.92'),cost['paid']+money('.01'))
        checks[j+2]=item(j+2,money('.90'),[money('.81'),money('.51'),money('.75')][r-1])
        out=s.follow(cost['paid'],checks,'strict',rule)
        assert out['due']==(j+2 if rule=='separate' else 15)
        rows.append(dict(rank=r,**cost,**out))
    totals=s.ledger(rows,0)
    assert totals['terminal']==money(8)-sum(q['paid'] for q in rows)+sum(q['recovered'] for q in rows)
    cases.append(dict(rows=rows,ledger=totals))
comparison=s.compare(*cases)
assert comparison['total_advantage']==money('.12') and comparison['without_best']==money('-.09')
count['staggered_sales_and_concentration']+=1
rows=list(cases[1]['rows'])
lost=rows[1]
rows[1]=dict(lost,status='unresolved_sale',recovered=None,change=None)
unknown=s.ledger(rows,0)
assert unknown['terminal'] is None and unknown['open_debit']==lost['paid']
assert unknown['cash']==cases[1]['ledger']['cash']-lost['recovered']
assert s.compare(cases[0],dict(rows=rows,ledger=unknown))['total_advantage'] is None
count['undischarged_purchase']+=1

result=dict(checks=dict(count),delay_seconds=[min(delays),max(delays)],
            synthetic_reversals=illustrations,staggered_gain_against_clock_usd=show(comparison['total_advantage']),
            staggered_gain_less_best_usd=show(comparison['without_best']))
data=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
out=HERE/'Synthetic.json'
if out.exists():
    assert data==out.read_bytes()
else:
    with out.open('xb') as f:
        f.write(data)
print('Independent timing, cost, missing-sale and funding controls passed.')
