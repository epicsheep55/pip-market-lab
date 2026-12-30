"""PIP-365. Compare the two independent sets of quotes and matched means."""
from collections import Counter
from datetime import datetime
from decimal import Decimal as D, getcontext
from fractions import Fraction as Q
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
f=runpy.run_path(str(HERE/'freeze.py'))
metrics=runpy.run_path(str(HERE/'metrics.py'))
sha,load,read,pack,save,encode,key=[f[x] for x in ('sha','load','read','pack','save','encode','key')]
FEES,FEEDS,NAMES,CASES,H,END=[f[x] for x in ('FEES','FEEDS','NAMES','CASES','H','END')]
choice,summarize,display=[metrics[n] for n in ('choice','summarize','display')]
SEAL='77293c2a4ef92860b7365b104c2c9207978fb33e664cde04512f465eaff3255e'
PRIMARY='05a0e43a8ef3dbd31f0ec9d2675ff314a5753325a5857b59d0d134212dbe922e'
CRITIC='f2f98610e2d39f1e0e8621cd15143b6a7c66aab4eef17e7bb31bad183415f98b'
VALUES='units buy sell debit credit net gross'.split()
TEXT='reason status entry exit'.split()
getcontext().prec=60


def check_term(r,rule):
    if r['status'] in ('close','open'):
        assert all(not r[c] for c in VALUES+['reason','entry','exit'])
        return
    if r['status'] in ('missing','unresolved'):
        assert not r['net'] and not r['gross'] and not r['credit']
        return
    assert r['status']=='ok'
    d,e,x=[datetime.fromisoformat(r[c]) for c in ('decision','entry','exit')]
    assert d+H==e<=x<=d+25*H<END
    assert r['reason']==('time' if x==d+25*H else 'stop')
    q,buy,sell,debit,credit,net,gross=[D(r[c]) for c in VALUES]
    fixed=D(r['micro'])/1_000_000
    floor,cap=D('.42'),D('.62')
    assert floor<=q*buy<debit==q*buy*D('1.001')+fixed
    assert debit<=cap<debit+rule['step']*buy*D('1.001')
    assert rule['minimum']<=q<=rule['maximum'] and q%rule['step']==0
    stress=(buy*D('.85')*D('.999')//rule['tick'])*rule['tick']
    for price in (buy,sell,stress):
        assert price>0 and price%rule['tick']==0
        assert max(rule['min_funds'],rule['quote_min'])<=q*price<=rule['quote_max']
    assert credit==q*sell*D('.999')-fixed>0
    assert net==credit-debit<=gross


def same(left,right):
    assert key(left)==key(right)
    for name in TEXT+VALUES:
        a,b=left[name],right[name]
        assert (D(a)==D(b) if name in VALUES and a and b else a==b),(key(left),name,a,b)


def keyed(rows):
    table={key(r):r for r in rows}
    assert len(table)==len(rows)
    return table


def case_key(r):
    return r['window'],r['feed'],str(r['micro'])


def ready():
    assert f['freeze'](False)==SEAL
    primary,critic=HERE/'retest',HERE/'critic'
    assert sha(primary/'Receipt.json')==PRIMARY and sha(critic/'Receipt.json')==CRITIC
    a,b=load(primary/'Receipt.json'),load(critic/'Receipt.json')
    assert a['parent']==b['inputs']['lead']==SEAL
    assert a['freeze']==sha(primary/'Freeze.json') and b['inputs']['seal']==sha(critic/'Frozen.json')
    assert a['original']==sha(f['SOURCE']/'Picks.csv')
    assert a['schedule']==sha(HERE/'breadth/Schedule.csv') and a['gaps']==sha(HERE/'recovery/Gaps.csv')
    assert a['plan']==sha(HERE/'Plan.md') and a['opportunities']==sha(f['OLD']/'Opportunities.csv')
    assert D(a['cash'])==8 and D(a['floor'])==D('.42') and D(a['cap'])==D('.62')
    assert a['size']==b['sizes']['Terms.csv']==24920
    for folder,doc in ((primary,a),(critic,b)):
        for name,digest in doc['files'].items():
            assert sha(folder/name)==digest
    return a,b


def inventory(a,b,pairs):
    daily=keyed(read(HERE/'retest/Terms.csv'))
    expected={(r['feed'],m,r['decision'],s) for r in pairs for m in FEES for s in NAMES}
    assert len(daily)==a['size'] and set(daily)==expected
    other=keyed(read(HERE/'critic/Terms.csv'))
    assert daily.keys()==other.keys()
    rules={s:{k:D(x) for k,x in vals.items()} for s,vals in load(f['BASE']/'teams/quantity_hold/Rules.json').items()}
    for k,row in daily.items():
        same(row,other[k])
        check_term(row,rules[k[3]])
    del other
    statuses=Counter(r['status'] for r in daily.values())
    assert statuses==a['statuses']==b['statuses']
    assert statuses['missing']==a['missing'] and statuses['unresolved']==a['unresolved']
    assert Counter(r['origin'] for r in daily.values())==a['origin']
    assert a['missing']+a['unresolved']==len(a['problems'])
    gaps=keyed(read(HERE/'recovery/Gaps.csv'))
    fresh=keyed(read(HERE/'retest/New.csv'))
    assert fresh.keys()==gaps.keys()=={k for k,r in daily.items() if r['origin']=='new'}
    assert len(fresh)==a['new_keys'] and a['size']-len(fresh)==a['reused']
    assert all(daily[k]==r for k,r in fresh.items())
    del fresh
    old=keyed(read(f['OLD']/'Opportunities.csv'))
    assert len(old)==a['matched']==3560 and not old.keys()&gaps.keys()
    for k,r in old.items():
        same(r,daily[k])
    recent=keyed(read(HERE.parent/'round37/retest/New.csv'))
    assert len(recent.keys()&daily.keys())==643
    for k in recent.keys()&daily.keys():
        same(recent[k],daily[k])
    extra=keyed(read(HERE/'recovery/Supplement.csv'))
    assert len(extra)==429 and all(k not in gaps and daily[k]['status']==r['status'] for k,r in extra.items())
    return daily

def rendered(r):
    return {k:display(x) for k,x in r.items()}


def compare(pairs,daily,b):
    decisions=[]
    for row in pairs:
        feed,stamp,selected=row['feed'],row['decision'],row['symbol']
        for fee in FEES:
            offers={s:daily[feed,fee,stamp,s] for s in NAMES}
            trial=choice(selected,offers)
            decisions.append(dict(feed=feed,micro=fee,decision=stamp,restart=row['restart'],**trial))
    assert len(decisions)==3560
    independent={case_key(r):r for r in read(HERE/'critic/Summary.csv')}
    exact={case_key(r):r for r in b['exact']}
    assert set(independent)==set(exact)==set(CASES)
    totals=[]
    proof={}
    for case in CASES:
        w,f,m=case
        selected=[r for r in decisions if r['feed']==f and r['micro']==m and (w=='full' or r['restart']=='1')]
        total=summarize(selected)
        omitted=summarize([r for r in selected if r['symbol']!='ZEC'])
        assert total['incomplete']==0
        peer=independent[case]
        for ours,theirs in [('nominations','eligible'),('eligible','winner_ok'),('sole','no_peer'),
                           ('matched','matched'),('peer_orders','peer_orders'),('vs_peer_ahead','positive'),
                           ('vs_peer_tie','tie'),('vs_peer_behind','negative')]:
            assert total[ours]==int(peer[theirs]),(case,ours,total[ours],peer[theirs])
        for ours,theirs in [('pick_net','winner_mean'),('peer_net','peer_mean'),('gap','difference')]:
            assert total[ours]==Q(exact[case][theirs]),(case,ours)
        tested=dict(picked_above_cash=total['pick_net']>0,above_peer=total['gap']>0)
        if w=='full':
            tested.update(no_zec_above_cash=omitted['pick_net']>0,no_zec_above_peer=omitted['gap']>0)
        label='|'.join(case)
        proof[label]=dict(tests=tested,passed=all(tested.values()),
                          exact={k:str(v) for k,v in total.items() if isinstance(v,Q)},
                          no_zec={k:str(v) for k,v in omitted.items() if isinstance(v,Q)})
        extra={f'nonzec_{k}':omitted[k] for k in ('nominations','matched','pick_net','peer_net','gap','median_gap')}
        totals.append(dict(window=w,feed=f,micro=m,days=487 if w=='full' else 122,
                           **total,**extra,failed=' '.join(name for name,test in tested.items() if not test)))
    return decisions,totals,proof


def reconcile(create):
    a,b=ready()
    pairs,calendar=f['schedule']()
    daily=inventory(a,b,pairs)
    events,rows,results=compare(pairs,daily,b)
    files={}
    files['Terms.csv']=save('Terms.csv',(HERE/'retest/Terms.csv').read_bytes(),create)
    files['Decisions.csv']=save('Decisions.csv',encode([rendered(r) for r in events]),create)
    files['Summary.csv']=save('Summary.csv',encode([rendered(r) for r in rows]),create)
    assert files['Terms.csv']==a['files']['Terms.csv']
    verified=dict(nominations=len(pairs),restart_nominations=sum(int(r['restart']) for r in pairs),
                  terms=len(daily),decisions=len(events),matched_comparisons=sum(t['category']=='matched' for t in events),
                  cases=len(rows),missing=a['missing'],unresolved=a['unresolved'])
    agreement=dict(freeze=SEAL,primary=PRIMARY,critic=CRITIC,schedule=a['schedule'],files=files,
                   verified=verified,calendar=calendar,comparisons=results,types=a['statuses'],uses=a['origin'],
                   reused=a['reused'],newly_priced=a['new_keys'],program=sha(HERE/'reconcile.py'),
                   passed=all(r['passed'] for r in results.values()),new_market_evidence=0,
                   new_quote_pairs=0,accepted_for_live_use=False,portfolio=False)
    print('Agreement.json',save('Agreement.json',pack(agreement),create))
    for name,pin in files.items():
        print(name,pin)
    print(verified,'passed',agreement['passed'])
    return agreement,events,rows


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    reconcile(bool(sys.argv[1:]))
