"""Alternative running aggregates, counterexamples and exact matching tests for PIP-133."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import coverage as c
import recount

TOTALS='489424079cf155c179c397821401a521f83f4b7b15a4ff575b7af31245b260dc'


def expect_rejected(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('missed invalid input')


def artificial():
    mem=c.Memory()
    name=('ETHUSDT',620000)
    assert mem.decide(0,name)=='insufficient'
    mem.observe(1,name,500)
    assert mem.decide(2,name)=='insufficient'
    mem.observe(3,name,0)
    assert mem.decide(4,name)=='margin'
    mem.observe(5,name,1)
    assert mem.decide(6,name)=='admit'
    assert mem.decide(6,('ETHUSDT',610000))=='insufficient'
    assert mem.decide(6,('XRPUSDT',620000))=='insufficient'
    mem.observe(7,name,-1)
    assert mem.decide(8,name)=='margin'
    mem.observe(9,name,None)
    expect_rejected(mem.decide,9,name)
    expect_rejected(mem.decide,8,name)
    assert mem.decide(10,name)=='unknown'
    mem.observe(11,name,1000)
    assert mem.decide(12,name)=='unknown'
    assert mem.decide(12,('ETHUSDT',610000))=='insufficient'
    assert recount.fits(6262000,620000,3100) and not recount.fits(6261999,620000,3100)
    assert recount.fits(6324000,620000,6200) and not recount.fits(6323999,620000,6200)
    # A shadow run can fund later tickets that a filtered subset can no longer afford.
    losses=[[0,'x',1,2,'stop',620000,None,-400000] for _ in range(6)]
    assert recount.booked(losses,3100)==(-2400000,0,False)
    assert recount.booked([],3100)==(0,0,True)


def validate():
    totals=c.read(c.HERE/'Totals.json',TOTALS)
    masks=c.read(c.HERE/'Decisions.json',recount.MASKS)
    assert totals==recount.verify()
    data=c.load()
    counted=Counter()
    distribution={}
    mismatches=[]
    for group in c.DATES:
        for rid in range(1,13):
            closed={}
            failed={}
            for period in c.PHASES:
                original=data[group,rid,period,'standard']
                stressed=data[group,rid,period,'stress']
                label=f'{group}/{rid:02d}/{period}'
                labels=[]
                skip_total=0
                retained=[]
                def prior(t,key):
                    if key in failed:
                        assert failed[key]<t
                        return 'unknown'
                    n,total,largest,when=closed.get(key,(0,0,0,-1))
                    assert when<t
                    if n<2:
                        return 'insufficient'
                    return 'admit' if total-largest>0 else 'margin'
                for trade in original['trades']:
                    t,name,_,exit_time,_,size,_,pnl,_=trade
                    key=(size,name)
                    label_now=prior(t,key)
                    labels.append(label_now)
                    if label_now=='admit':
                        retained.append(trade)
                    else:
                        skip_total+=pnl
                    n,amount,top,_=closed.get(key,(0,0,0,-1))
                    closed[key]=n+1,amount+pnl,max(top,pnl),exit_time
                missing=original['unresolved']
                choice=None
                if missing:
                    key=(missing['size'],missing['asset'])
                    choice=prior(missing['decision'],key)
                    failed[key]=missing['unknown']
                if period=='explore':
                    continue
                result=totals['paths'][label]
                assert labels==masks[label] and result['unresolved_decision']==choice
                counted['scored_sales']+=len(labels)
                counted['unknown_exit_decisions']+=int(missing is not None)
                assert result['retained_booked_net']==original['closed_net']-skip_total
                assert result['retained']==len(retained)
                full=original['net']
                if full is None:
                    assert result['net'] is result['without_best'] is result['stress'] is None
                else:
                    assert result['net']==full-skip_total
                    assert result['improvement']==-skip_total
                    reduced=[r[7] for r in retained]
                    if reduced and max(reduced)>0:
                        reduced.remove(max(reduced))
                    assert result['without_best']==sum(reduced)
                distribution[label]=dict(Counter(r[1] for r in retained))
                higher=[]
                for trade in retained:
                    exact=[other for other in stressed['trades'] if other[:6]==trade[:6]]
                    assert len(exact)<=1
                    if exact:
                        higher.append(exact[0][7])
                    else:
                        other_sizes=[other[5] for other in stressed['trades'] if other[:5]==trade[:5]]
                        mismatches.append(dict(key=label,decision=trade[0],symbol=trade[1],
                                               ticket=trade[5],otherwise_matching_sizes=other_sizes))
                assert result['stress_matched']==len(higher)
                assert result['stress_unmatched']==len(retained)-len(higher)
                if full is not None:
                    assert result['stress']==(sum(higher) if len(higher)==len(retained) else None)
                counted['retained']+=len(retained)
                counted['stress_exact']+=len(higher)
                counted['paths']+=1
    assert counted['paths']==48 and not any(totals['eligible'].values())
    # Explicit look-ahead witness. Stop after yielding a decision with an invalid future exit.
    one=deepcopy(data['majors',1,'later','standard'])
    one['trades'][0][3]=-1
    flow=c.events(one)
    assert next(flow)[1]=='decide'
    expect_rejected(next,flow)
    assert c.digest(c.LAB/'prior_margin'/'Plan.md')==c.PLAN
    return dict(verified=dict(counted),totals=TOTALS,verification=c.digest(Path(__file__)),
                mismatches=mismatches,retained_symbol_counts=distribution)


if __name__=='__main__':
    c.environment()
    artificial()
    result=validate()
    print(c.emit('Verification.json',result),result['verified'])
