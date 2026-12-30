"""Compare every field and every disposition against the precommitted counterpart."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from account import *
AC='sales cash no_best no_asset drawdown positive stops passive usual missing unresolved'.split()
IDENTITY='period strategy micro'.split()
def cases(where):
    c={}
    for r in rows(where/'Accounts.csv'):
        key=tuple(r[k] for k in IDENTITY)
        assert key not in c and key[0]in PERIODS and key[1]in KEYS and int(key[2])in FEES
        c[key]=tuple(D(r[f]) for f in AC)
        assert c[key][-2:]==(0,0)
    assert len(c)==36
    return c
def groups(where,stats):
    grouped={k:[]for k in stats}
    for r in rows(where/'Sales.csv'):
        k=tuple(r[n]for n in IDENTITY)
        row=tuple(r[f] if i<5 else D(r[f])for i,f in enumerate(COLS[:-1]))
        assert (not grouped[k] or grouped[k][-1][3]<row[0]) and row[0]<row[2]<=row[3]
        amount=D(8) if not grouped[k] else grouped[k][-1][-1]
        assert row[9]-row[8]==row[10] and amount+row[10]==row[11]
        grouped[k].append(row)
    for k,seq in grouped.items():
        assert (len(seq),seq[-1][-1])==stats[k][:2]
    return grouped
def check(mode,totals,history):
    assert mode in ('save','verify')
    source=DIR/'Receipt.json'
    assert hashed(source)=='d9f79f605e321de5083c6d04c6fa45506df03dc7f08002d3b5bb0ce8e531561f'
    for n,h in data(source)['files'].items():assert hashed(DIR/n)==h
    assert data(DIR/'Account-method.json')==safe()
    assert hashed(CALC/'Accounts.csv')==totals and hashed(CALC/'Sales.csv')==history
    own=cases(DIR)
    alternate=cases(CALC)
    assert own==alternate,[(k,v,alternate[k])for k,v in own.items()if v!=alternate[k]][:1]
    a,b=[groups(path,own)for path in (DIR,CALC)]
    assert a==b
    from datetime import datetime
    decisions={(r['period'],r['decision_utc']):r for r in rows(CALC/'Choices.csv')}
    impacts={(r['period'],r['micro']):r for r in rows(DIR/'Attribution.csv')}
    metrics=[]
    checks=0
    for (p,n,x),seq in b.items():
        clock='later' if p=='recent' else p
        asset=Counter()
        monthly=Counter()
        for r in seq:
            assert decisions[clock,r[0]][n]==r[1]
            asset[r[1]]+=r[10]
            monthly[r[3][:7]]+=r[10]
        start,end=PERIODS[p]
        full=[mo for mo in monthly if mo not in {'2024-07','2025-07','2026-12'}]
        size={'early':11,'later':16,'recent':4}[p]
        assert len(full)<=size
        best=max(asset,key=asset.get)
        assert seq[-1][-1]-max(D(0),asset[best])==own[p,n,x][3]
        metrics.append(dict(period=p,strategy=n,micro=x,positive=sum(monthly[t]>0 for t in full),complete_months=size,
           active_months=len(full),asset_if_positive=best if asset[best]>0 else '',positive_net=max(0,asset[best]),
           unchanged_cash=seq[-1][-1],without_largest_month=seq[-1][-1]-max(D(0),*monthly.values())))
        if n!='weekly':continue
        hit=impacts[p,x]
        repeat={(z[0],z[1]):z[10] for z in b[p,'confirmed',x]}
        eligible=[t for t in seq if decisions[clock,t[0]]['confirmed']==t[1]]
        independent=[t for t in seq if not decisions[clock,t[0]]['confirmed']]
        shared=[t for t in eligible if t[:2]in repeat]
        lost=[t for t in eligible if t[:2]not in repeat]
        before={t[:2]for t in seq}
        added=[v for k,v in repeat.items()if k not in before]
        assert len(seq)==len(eligible)+len(independent)
        amount=lambda z:sum((t[10]for t in z),D(0))
        expect=dict(usual=len(seq),supported=len(eligible),supported_net=amount(eligible),unsupported=len(independent),
             unsupported_net=amount(independent),same=len(shared),change_shared=sum(repeat[t[:2]]for t in shared)-amount(shared),
             displaced=len(lost),displaced_net=amount(lost),added=len(added),added_net=sum(added),delta=sum(repeat.values())-amount(seq))
        assert all(D(hit[k])==v for k,v in expect.items())
        checks+=len(expect)
    count=sum(len(x)for x in a.values())
    artifact=dict(ledger=hashed(source),code=hashed(DIR/'reconcile.py'),external=[totals,history],accounts=len(a),
        account_numbers=len(a)*len(AC),sales=count,sale_fields=count*len(COLS[:-1]),attribution_fields=checks,aligned=True,
        decisions=len(decisions)*3,sample=128,by_month=keep(DIR/'Calendar.csv',table(metrics),mode=='save'))
    print(keep(DIR/'Agreement.json',pack(artifact),mode=='save'),artifact['sales'],artifact['sale_fields'],checks)
if __name__=='__main__':check(*sys.argv[1:])
