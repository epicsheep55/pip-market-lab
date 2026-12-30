"""Timing diagnosis. Compare distinct feasible dates within a month, coin and UTC hour. No trading."""
from decimal import getcontext
from fractions import Fraction as F
from statistics import median
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prices import *
PRICES='c7bb221b9f273045af10e80654c02bae413130187c28099f65f1e9a46ac3ac09'
GROUPS=('all','zec','other')
def digest():
    info=inputs()
    assert hashed(ROOT/'Prices.json')==PRICES
    receipt=data(ROOT/'Prices.json')
    assert receipt['calendar']==CALENDAR and receipt['program']==hashed(ROOT/'prices.py')
    assert receipt['ledger']==hashed(ROOT/'Opportunities.csv')
    return info
def decimal(x):
    return ''if x is None else D(x.numerator)/x.denominator
def average(xs):
    return sum(xs,F(0))/len(xs) if xs else None
def top(totals):
    return max((k for k in sorted(totals)if totals[k]>0),key=totals.get,default='')
def summarize(base,subset):
    n=Counter(len(r[2])for r in subset)
    when={r[0]:r[3]for r in subset if r[2]}
    assert len(when)==len(subset)-n[0]
    monthly=defaultdict(F)
    for d,diff in when.items():monthly[d[:7]]+=diff
    best=top(when)
    month=top(monthly)
    values=sorted(when.values())
    minus_one=[x for k,x in when.items()if k!=best]
    minus_month=[x for k,x in when.items()if k[:7]!=month]
    net=sum((r[1]for r in subset),D(0))
    summary=dict(**base,selections=len(subset),paired=len(when),positive=sum(x>0 for x in values),
        peers=sum(x*y for x,y in n.items()),mean=decimal(average(values)),median=decimal(median(values)if values else None),
        no_best=decimal(average(minus_one)),no_month=decimal(average(minus_month)),net=net,
        unpaired=n[0],min_peers=min(n)if n else '',one_peer=n[1],best_decision=best,best_month=month,
        removed_month_count=len(values)-len(minus_month),months=len(monthly),
        distinct_peer_dates=len({stamp for r in subset for stamp in r[2]}),
        distinct_peer_lots=len({(r[4],stamp)for r in subset for stamp in r[2]}))
    return summary,[dict(**base,peers=k,selections=n[k])for k in range(31)]
def match(accounts,book):
    out,groups=[],defaultdict(list)
    used=Counter()
    for (p,m),seq in sorted(accounts.items()):
        lo,hi=PERIODS[p]
        for selected_row in seq:
            t=selected_row['decision']
            s=selected_row['symbol']
            a=archive(p)
            original=book[key(selected_row)]
            assert original['status']=='ok' and norm(original)==norm(selected_row)
            dates={}
            rejected=Counter()
            for offset in range(-30,31):
                z=v.epoch(t)+offset*24*v.H
                if z<lo or z+25*v.H>=hi:continue
                u=v.iso(z)
                if u[:7]!=t[:7]:continue
                k=a,m,u,s
                row=book[k]
                used[k]+=1
                if not offset:continue
                if row['status']=='ok':dates[u]=F(D(row['net']))
                else:rejected[row['status']]+=1
            assert set(rejected)<={'open','close'} and t not in dates and len(dates)<=30
            value=D(selected_row['net'])
            mean=average(list(dates.values()))
            diff=F(value)-mean if dates else None
            out.append(dict(period=p,micro=m,decision=t,symbol=s,net=value,peers=len(dates),
                            peer_mean=decimal(mean),difference=decimal(diff),month=t[:7],hour=t[11:13],
                            close_rejects=rejected['close'],open_rejects=rejected['open'],peer_dates='|'.join(sorted(dates))))
            for g in ('all',category(s)):groups[p,m,g].append((t,value,tuple(dates),diff,s))
    assert used==keys_for(accounts)
    return out,groups
def main(save):
    info=digest()
    accounts=selected()
    book={}
    for r in rows(ROOT/'Opportunities.csv'):
        k=(r['venue'],int(r['micro']),r['decision'],r['symbol'])
        assert k not in book
        book[k]=r
    assert len(book)==info['unique'] and set(book)==set(keys_for(accounts))
    getcontext().prec=65
    diffs,groups=match(accounts,book)
    assert len(diffs)==info['selected']
    accounting=sum(1+r['peers']+r['close_rejects']+r['open_rejects'] for r in diffs)
    assert accounting==info['requests']
    headers,coverage,tests=[],[],{}
    for p,m in sorted(accounts):
        layer={}
        for g in GROUPS:
            base=dict(period=p,micro=m,group=g)
            s,n=summarize(base,groups[p,m,g])
            layer[g]=s
            headers.append(s)
            coverage.extend(n)
        allrows=layer['all']
        for name in ('selections','paired','peers','net','positive'):
            assert allrows[name]==layer['zec'][name]+layer['other'][name]
        positive=lambda row,field:row[field]!='' and row[field]>0
        checks=dict(matched=allrows['paired']==allrows['selections']>0,
                mean=positive(allrows,'mean'),no_zec=positive(layer['other'],'mean'),
                no_best=positive(allrows,'no_best'),no_month=positive(allrows,'no_month'))
        tests[f'{p}|{m}']=dict(full=all(checks.values()),checks=checks,
              restart_warning=not (checks['mean'] and allrows['net']>0)if p=='recent'else None)
    strong=all(t['full'] for k,t in tests.items()if not k.startswith('recent|'))
    seal=dict(plan=SOURCES['timing/Plan.md'],prices=PRICES,program=hashed(ROOT/'compare.py'),
        results={fn:keep(ROOT/fn,table(seq),save)for fn,seq in [('Differences.csv',diffs),('Summary.csv',headers),('PeerCounts.csv',coverage)]},
        check=tests,strong=strong)
    print(keep(ROOT/'Receipt.json',pack(seal),save),seal['results']['Differences.csv'],strong)
    for r in headers:
        print(*[r[k]for k in ('period','micro','group','paired','selections','positive','peers','min_peers')],
           *(round(r[k],7) if r[k]!=''else 'missing'for k in ('mean','median','no_best','no_month','net')),r['best_month'])
if __name__=='__main__':
    cmd,=sys.argv[1:]
    assert cmd in ('save','verify')
    main(cmd=='save')
