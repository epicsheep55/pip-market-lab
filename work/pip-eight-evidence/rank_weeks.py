"""A paired ranking test on archived, decision-time forecasts. Read-only inputs."""
import itertools
import math
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from statistics import mean

import native as n
import weekly as w
from native import D, L, S, T, U, ok


FILES=('Ranking.md','rank_weeks.py','test_rank_weeks.py','weekly.py','weekly-recent.json',
       'weekly-lock.json','native.py','calibration-recent.json')
RECORD='monthly-ranking.json'
TERMS=('base','stress')


def decision(row, fr):
    """Only a forecast made before the opening bar can affect this score."""
    price=row['price']
    cash=math.floor((8-.01*price)*U+1e-7)
    ok(cash>=0 and cash/U+.01*price<=8+1.e-9, 'opening balance')
    amount,_=n.affordability(cash,10_000_000,price,fr.fee,full=fr.full)
    if not amount:
        return None
    estimates=[w.estimate(amount,price,row[key],fr) for key in ('mc','history')]
    score=min(estimates)
    ok(all(map(math.isfinite, estimates)) and (score>0)==w.gate(0,amount,price,row,fr),'score')
    return dict(score=score, cash=cash, target=amount)


def settle(q,t,prediction,fr):
    at=t+S
    if any(k not in q for k in range(at,at+T,S)):
        return dict(reason='missing price')
    price=q[at][0]
    amount,_=n.affordability(prediction['cash'],10_000_000,price,fr.fee,full=fr.full)
    if not amount:
        return dict(reason='unfunded at entry')
    result=w.observed(q,t)
    ok(result==n.exit_at(q,at),'exit disagrees')
    end,sale,why=result
    ok(at<end<=at+T and price>0 and sale>0 and why in ('time','target','stop'),'exit')
    qty=math.floor(amount/U/price*(1-fr.bps/1e4)*L)
    receipt=math.floor(qty/L*sale*(1-fr.bps/1e4)*U)
    fee=fr.fee*(price+sale)/L
    base=(receipt-amount)/U-fee
    stress=(receipt*99//100-amount)/U-fee
    ok(0<qty and 0<receipt and stress<=base and math.isfinite(base) and math.isfinite(stress),'invalid result')
    return dict(reason='observed',score=prediction['score'],base=base,stress=stress,
                principal=amount,target=prediction['target'],quantity=qty,sale=receipt,fee=fee,
                stop=why=='stop',end=end)


def pairs(rows):
    out=Counter()
    for a,b in itertools.combinations(rows,2):
        out['n']+=1
        for key in TERMS:
            u=a['score']-b['score']
            v=a[key]-b[key]
            ok(math.isfinite(u) and math.isfinite(v),'nonfinite comparison')
            out[key]+=0.5 if u==0 or v==0 else float((u>0)==(v>0))
    if not out['n']:
        return None
    return {key:out[key]/out['n'] for key in TERMS} | dict(n=out['n'])


def intervals(months):
    ok(len(months)==12,'year required')
    if sum(x is not None for x in months)<6:
        return None
    rng=random.Random(19)
    samples={k:[] for k in TERMS}
    for _ in range(10_000):
        first=[rng.randrange(12) for _ in range(6)]
        chosen=[months[(i+d)%12] for i in first for d in (0,1)]
        observed=[v for v in chosen if v is not None]
        if observed:
            for k in TERMS:
                samples[k].append(sum(x[k] for x in observed)/len(observed))
    result={}
    for k,values in samples.items():
        vals=sorted(values)
        ok(len(vals)>=9500,'too few paired draws')
        result[k]=[vals[int(.025*len(vals))], vals[math.ceil(.975*len(vals))-1]]
    return result


def annual(data, year):
    good=[x for x in data if x['reason']=='observed']
    monthly=[pairs([r for r in good if n.iso(r['t'])[:7]==f'{year}-{month:02d}']) for month in range(1,13)]
    usable=[z for z in monthly if z is not None]
    results={k:mean(z[k] for z in usable) if usable else None for k in TERMS}
    band=intervals(monthly)
    counts=dict(Counter(x['reason'] for x in data))
    return dict(**results,year=year,months=len(usable),pairs=sum(z['n'] for z in usable),
                calendar=len(data),weeks=len(good),reasons=counts,interval=band,
                positive_estimates=sum(x['score']>0 for x in good),
                clears=bool(band and all(band[k][0]>.5 for k in TERMS)))


def summarize(data):
    ok([r['t'] for r in data]==w.schedule(*w.calendar('recent')),'calendar missing')
    result={}
    for label in ('cap','full'):
        result[label]=[annual([dict(row[label],t=row['t']) for row in data if n.iso(row['t'])[:4]==str(year)],year)
                       for year in (2025,2026)]
    ok(all(x['weeks']>=y['weeks'] for x,y in zip(result['cap'],result['full'])),'reserve subset')
    result['promising']=all(x['clears'] for label in ('cap','full') for x in result[label])
    return result


def sources():
    w.plancheck()
    sums=n.hashes(FILES)
    ok(sums['weekly-recent.json']=='78b609d1347d985bb0c2f79798e99fb414df8c9b8fc96e4d2909367cd805a8ac'
       and sums['weekly-lock.json']=='bf8d3d3d8e4322e3f93c36ce002c9abd650ff34290d391ff4e6a3f1b1e7d20f5'
       and sums['Ranking.md']=='a4d8035f25a0cbb6b070d25973278bca1514273503894344e7930695fe9d6ca0','study changed')
    return sums


def audit():
    sums=sources()
    q=w.data('recent')
    forecasts=n.read('weekly-recent.json')['forecasts']
    members={z['t']:z for z in n.read('calibration-recent.json')['rows']}
    ok(len(forecasts)==len(members)==103,'forecast count')
    identity=n.sha(n.dump(n.read('weekly-lock.json')))
    ledger=[]
    for d in forecasts:
        t=d['t']
        ok(datetime.fromtimestamp(t,timezone.utc).weekday()==0,'weekday')
        cached=n.read(f"weekly-cache/recent/{t}.json")
        prior=n.sha(n.dump([[x,q.get(x)] for x in range(t-60*D,t,S)]))
        ok(cached['lock']==identity and cached['prior']==prior and cached['result']==d,'forecast vintage')
        if d['why']=='ok':
            ok(d['latest']<t and d['n']>=20 and d['price']==q[t-S][3]
               and d['pool']==n.sha(n.dump(w.blocks(q,t))),'post-signal input')
        current=dict(t=t)
        for label in ('cap','full'):
            if d['why']!='ok':
                current[label]=dict(reason='no forecast')
                continue
            fr=w.FILL[label]
            before=decision(d,fr)
            got=settle(q,t,before,fr) if before else dict(reason='unfunded at decision')
            if got['reason']=='observed':
                ok('label' in members[t] and got['stop']==(members[t]['label']=='stop'),'coverage')
            current[label]=got
        ledger.append(current)
    summary=summarize(ledger)
    ok(sources()==sums,'source changed')
    print(n.write(RECORD,dict(files=sums,rows=ledger,summary=summary)))
    print(summary)


def report():
    stored=n.read(RECORD)
    ok(stored['files']==sources() and summarize(stored['rows'])==stored['summary'],'ranking record')
    return stored['summary']


if __name__=='__main__':
    if sys.argv[1]=='audit':
        audit()
    elif sys.argv[1]=='status':
        print(report())
