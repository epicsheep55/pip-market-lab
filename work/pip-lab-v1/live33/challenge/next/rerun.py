"""PIP-470 follow-up only. Remove one predetermined decision from the schedule."""
import sys,json,csv,runpy
from pathlib import Path
from fractions import Fraction as Q
from collections import Counter
from itertools import product
from hashlib import sha256

HOME=Path(__file__).resolve().parent
PREV=HOME.parent
LAB=PREV.parents[1]
IDEAS=LAB/'live33/ideas'
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)

def digest(p):
    assert p.resolve()==p and p.is_relative_to(LAB)
    return sha256(p.read_bytes()).hexdigest()

def load(p):
    return json.loads(p.read_bytes())

def validate():
    cert={
        HOME/'Scope.md':'64e2066775fdcd73c0ed6b93bd8cdf12c654d71460ab9dddeb74aa0e2a04f389',
        PREV/'Release.json':'e5f7af75dec246dd8b4a7ce26af0275c3717b9825141e12fb18a439a6f081b43',
        IDEAS/'event/Scope.md':'ae680c588f2c47f45cfa6b4a66458747cb9f07a4c32bf7db341af3912eabb442',
        IDEAS/'residual/event/Event.csv':'630cc07a89544ea28a4785de89f2d70fa83b40842c01f9473a141e6680787335',
        IDEAS/'critic/event/Exposure.json':'141c2513401b252f93f5257f714f9a5cdade4ac6fe945e5b98a2c68545e6fe79',
    }
    for p,expected in cert.items():
        assert digest(p)==expected,p
    for name,pin in load(PREV/'Release.json').items():
        assert digest(PREV/name)==pin,name
    return {p.relative_to(LAB).as_posix():h for p,h in cert.items()}

PINS=validate()
a=runpy.run_path(str(PREV/'agree.py'))
c,d=a['c'],a['d']
E=runpy.run_path(str(PREV/'effects.py'))
stamp,hour,OLD,FEEDS,WINDOWS,END=(d[k] for k in ('stamp','hour','OLD','FEEDS','WINDOWS','END'))
exact=E['exact']
EVENT=hour('2025-10-08T18:00Z')
FINANCIAL='units buy sell debit credit net gross settled cap'.split()
def store(filename,result,create=False):
    blob=(json.dumps(result,sort_keys=True,indent=2,default=exact)+'\n').encode('ascii')
    p=HOME/filename
    if create and not p.exists():
        with p.open('xb') as f:
            f.write(blob)
    assert p.read_bytes()==blob,filename
    return digest(p)

def ledgers(name):
    found=d['group'](IDEAS/name,True)
    for (w,f,m),rows in d['group'](OLD/name).items():
        assert (w,f,f,m) not in found
        found[w,f,f,m]=rows
    assert set(found)==set(product(WINDOWS,FEEDS,FEEDS,('0','200')))
    return found

def convert(row,plan):
    fact={k:hour(row[k]) for k in ('decision','entry','exit')}
    fact.update({k:row[k] for k in ('symbol','reason')})
    fact.update({k:Q(row[k]) for k in FINANCIAL})
    sym,hold=plan[fact['decision']]
    assert fact['symbol']==sym and int(row.get('hours',hold))==hold
    fact['hours']=hold
    return fact

def render(sale):
    return {k:stamp(v) if k in ('decision','entry','exit') else v for k,v in sale.items()}

def track(rows,trades):
    """Reconcile nominal, available and settled money on every sizing review."""
    cash=Q(8)
    pending=None
    sizing={}
    blocked={}
    for row in rows:
        moment=row['decision']
        if pending is not None and pending['exit']<moment:
            cash+=pending['credit']
            assert pending['settled']==cash
            pending=None
        if row['status'] in ('close','open','bought'):
            assert pending is None
            sizing[moment]=cash
        if row['status']=='busy':
            assert pending is not None and moment<=pending['exit']
            blocked[moment]=pending['decision']
        if row['status']=='bought':
            pending=trades[moment]
            assert pending['cap']==min(Q('0.62'),cash/10)
            assert pending['debit']<=pending['cap']
            cash-=pending['debit']
    if pending is not None:
        cash+=pending['credit']
        assert pending['settled']==cash
    assert cash==8+sum(s['net'] for s in trades.values())
    return {t:v for t,v in sizing.items() if t>EVENT},blocked

def historical(k,report,raw,old_reviews,plan,engine,tape,rules):
    w,signal,execution,m=k
    assert w=='full' and plan[EVENT]==('ZEC',72)
    original={s['decision']:s for s in [convert(r,plan) for r in raw]}
    assert len(original)==len(raw)==int(report['sales'])
    original_cash=Q(report['cash'])
    assert 8+sum(s['net'] for s in original.values())==original_cash
    event=original[EVENT]
    assert event['entry']==EVENT+1 and event['symbol']=='ZEC' and event['hours']==72
    booked=original_cash-event['net']
    # The only change. At D suppress the nomination without consulting any later fields.
    changed=plan.copy()
    changed[EVENT]=('',0)
    result,reviews,sales=engine(hour(WINDOWS[w]),hour(END),signal,execution,int(m),changed,tape,rules)
    assert result['missing']==result['unresolved']==result['outstanding_debit']==0 and result['cash'] is not None
    rerun={s['decision']:s for s in sales}
    assert len(rerun)==len(sales)==result['sales'] and EVENT not in rerun
    old=[dict(decision=hour(r['decision']),status=r['status'],symbol=r['symbol']) for r in old_reviews]
    old_sizing,old_blocked=track(old,original)
    new_sizing,new_blocked=track(reviews,rerun)
    changes=[]
    for before,after in zip(old,reviews,strict=True):
        t=before['decision']
        assert t==after['decision']
        if t==EVENT:
            assert before['status']=='bought' and after['status']=='blank'
            continue
        assert before['symbol']==after['symbol']==plan[t][0]
        if before['status']!=after['status']:
            assert t>EVENT
            changes.append(dict(decision=stamp(t),symbol=plan[t][0],hours=plan[t][1],
                old=before['status'],new=after['status'],
                previously_held=stamp(old_blocked[t]) if t in old_blocked else '',
                now_held=stamp(new_blocked[t]) if t in new_blocked else ''))
    assert all(original[t]==rerun[t] for t in original if t<EVENT)
    assert {t for t in original if t<EVENT}=={t for t in rerun if t<EVENT}
    added=sorted(rerun.keys()-original.keys())
    dropped=sorted(original.keys()-rerun.keys()-{EVENT})
    common=sorted((set(original)&set(rerun))-{t for t in original if t<EVENT})
    fields=Counter()
    for t in common:
        fields.update(n for n,v in original[t].items() if rerun[t][n]!=v)
    more=sum((rerun[t]['net'] for t in added),Q(0))
    less=sum((original[t]['net'] for t in dropped),Q(0))
    paired=sum((rerun[t]['net']-original[t]['net'] for t in common),Q(0))
    diff=more-less+paired
    assert diff==result['cash']-booked
    threshold=Q('6.20')
    caps=lambda money:min(Q('.62'),money/10)
    common_sizing=old_sizing.keys()&new_sizing.keys()
    return dict(window=w,signal=signal,execution=execution,micro=m,old_cash=original_cash,booked=booked,
        chronological=result['cash'],chronological_minus_booked=diff,event_net=event['net'],event=render(event),
        old_sales=len(original),new_sales=len(rerun),stops=result['stops'],reviews=len(reviews),
        omitted_decisions=1,later_added=[render(rerun[t]) for t in added],later_dropped=[render(original[t]) for t in dropped],
        added_net=more,dropped_net=less,common_change=paired,common_later=len(common),changed_fields=dict(fields),
        prior_min_cash=min(old_sizing.values()),new_min_cash=min(new_sizing.values()),new_headroom=min(new_sizing.values())-threshold,
        old_sizing_reviews=len(old_sizing),new_sizing_reviews=len(new_sizing),matched_sizing=len(common_sizing),
        changed_caps=sum(caps(old_sizing[t])!=caps(new_sizing[t]) for t in common_sizing),
        below_threshold=sum(v<threshold for v in new_sizing.values()),status_changes=changes,
        missing=result['missing'],unresolved=result['unresolved'],outstanding_debit=result['outstanding_debit'])

def run(create=False):
    receipt,summary=a['compare']()
    assert receipt=='25e4f1f8bbd04bcdcb528f83896e6827d6711aeeff094ee59815e9cecf4b5e9f'
    _,tape,engine,schedules,rules=c['validate_inputs']()
    sales=ledgers('Sales.csv')
    reviews=ledgers('Reviews.csv')
    path={}
    for k,reported in summary.items():
        w,s,x,m=k
        if w=='full':
            path[k]=historical(k,reported,sales[k],reviews[k],schedules[s],engine,tape,rules)
        else:
            assert hour(WINDOWS[w])>EVENT
            assert all(hour(r['decision'])>EVENT for r in reviews[k]+sales[k])
            assert not any(hour(r['decision'])==EVENT for r in sales[k])
            amount=Q(reported['cash'])
            path[k]=dict(window=w,signal=s,execution=x,micro=m,old_cash=amount,booked=amount,chronological=amount,
                         event_net=Q(0),omitted_decisions=0,unchanged_by_date=True)
    effects=[]
    for w,m in product(WINDOWS,('0','200')):
        refs=[path[w,s,x,m] for s,x in product(FEEDS,FEEDS)]
        effects.append(dict(window=w,micro=m,**{label:E['effects'](*(r[label] for r in refs))
                      for label in ('old_cash','booked','chronological')}))
    data=dict(study='PIP-470 follow-up',scope=PINS,code=digest(HOME/'rerun.py'),original_agreement=receipt,
              original_paths=16,full_counterfactuals=8,reused_unaffected_restarts=8,
              accounts=list(path.values()),effects=effects,missing=0,unresolved=0,fresh_sales=0,decision='HOLD')
    return store('Chronology.json',data,create),data

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--seal'])
    pin,data=run(bool(sys.argv[1:]))
    print(pin)
    for row in data['accounts']:
        if row['window']=='full':
            print(row['signal'],row['execution'],row['micro'],exact(row['booked']),exact(row['chronological']),
                  row['new_sales'],exact(row['new_min_cash']),row['changed_fields'],row['status_changes'])
    for r in data['effects'][:2]:
        print(r['micro'],{k:exact(v) for k,v in r['chronological'].items()})
