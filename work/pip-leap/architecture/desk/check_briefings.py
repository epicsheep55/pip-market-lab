"""Recheck the manager's first briefing against saved, public or artificial observations."""
from pathlib import Path
from collections import Counter,defaultdict
from fractions import Fraction
import json,gzip,hashlib
A=Path(__file__).resolve().parent
G=A.parents[1]/'director'
P=A.parent/'priority'
C=A.parent/'handoffs'
def verify(b,m='inconsistent briefing'):
    if not b:raise ValueError(m)
def raw(p,sha):
    verify(p.resolve()==p)
    blob=p.read_bytes()
    verify(hashlib.sha256(blob).hexdigest()==sha,p.name)
    return blob
def simple(p,sha):return json.loads(raw(p,sha))
def pair_checks():
    data=simple(C/'public-08.json','ecd2f2ba24d9c99b146ce60655eb807a1652606be3632bedcd7f0dfbbef836d0')
    x={r['comparison']:r for r in data['comparisons']}
    cohort=x['10vs9'];cash=x['cash'];matched=x['random']
    verify((cohort['paired'],cohort['selected'],cohort['starts'])==(4,14,3))
    verify(round(cohort['net'],3)==-.131 and cohort['remove_asset']['SKYUSDT']>0)
    verify(cash['starts']==8 and cash['paired']==24 and matched['starts']==8)
    rows=defaultdict(lambda:defaultdict(list))
    for r in data['records']:
        if r['comparison']in ('random','cash'):
            verify(r['status']=='priced')
            rows[r['comparison']][r['slot']].append(r['net'])
    from statistics import mean
    for k in rows:verify(abs(mean(mean(a)for a in rows[k].values())-x[k]['net'])<1e-9)
    verify(round(cash['net'],4)==-.1279 and round(cash['net']-matched['net'],4)==-.2359)
    verify(1316==208*6+68 and round(131600/(208*8),2)==79.09)
    return {'mean':cash['net'],'random':cash['net']-matched['net'],'pairs':cohort['paired']}

def shadow(r,seat):
    offers={o['i']:o for o in r['offers']}
    warning=set(seat['warnings'])
    ordered=seat['after']
    candidate=ordered.copy()
    def hinted(i):
        z=offers[i]
        return (i not in warning and not z['rejected']and not z['apparent_risk']
            and 0<=z['age']<=90 and z['venue']=='pumpswap')
    def eligible(i):
        v=offers[i]
        return (i in warning or v['venue']!='pumpswap'or v['rejected']or v['apparent_risk'])
    def count(m,l):return len({offers[k][m]for k in l})
    if ordered==seat['before']:
        for k in seat['available']:
            if k in ordered or k==r['retry'] or not hinted(k):continue
            possible=[j for j,i in enumerate(ordered)if i!=r['retry'] and eligible(i) and
                count('venue',[k]+ordered[:j]+ordered[j+1:])>=count('venue',ordered)]
            if possible:
                candidate[max(possible)]=k
                break
    verify([int(hinted(i))for i in ordered]==seat['hints'])
    def items(l):return [(r['world'],i,offers[i]['issuer'])for i in l if hinted(i)]
    dif=[r['world'],r['cycle'],ordered,candidate,count('issuer',ordered),count('issuer',candidate)]
    return (dif if ordered!=candidate else None),items(ordered),items(candidate)
def check_diagnostics():
    active=simple(G/'first-indication.json','e30516bc6bd3bb17741fd22f56780ed3f648798745864f17a66ac463f87ddd2d')
    proposed=simple(G/'shadow-tickets.json','29278be85fca20f703d41b3d38dfbc76ab5cb2d6fc7db486ddf93bb85729f45c')
    ledger=raw(P/'matched.ndjson.gz','61e1b603c0b964de6e1ad70e58a55d8035edbd483beba44d213e028b132bc794')

    pin=simple(P/'tape-lock.json','8992233a864fd21d76cced6e5bca184b0f47cd1f65afba268c53577c7be4cda6')
    tape=raw(P/'worlds.ndjson.gz',pin['inputs'])
    count=Counter();worlds=Counter();ours=[]
    issuers=defaultdict(set)
    appearances={'original':{},'shadow':{}}
    for src,out in zip(gzip.decompress(tape).splitlines(),gzip.decompress(ledger).splitlines(),strict=True):
        frame,z=json.loads(src),json.loads(out)
        seat=z['base']
        verify((frame['cycle'],frame['world'])==(z['cycle'],z['world']))
        diff,left,right=shadow(frame,seat)
        if diff:
            ours.append(diff)
            count['loss_issuer']+=diff[-1]<diff[-2]
        for nm,rows in zip(('original','shadow'),(left,right)):
            for w,i,issuer in rows:
                count[nm]+=1
                issuers[nm].add((w,issuer))
                key=(w,i)
                appearances[nm].setdefault(key,(z['cycle'],issuer))
        by={v['i']:v['age']for v in frame['offers']}
        hints=[s for s in seat['slots']if s['hint']==1]
        if len(hints)>=2:
            first=hints[0]
            latest=min(hints,key=lambda s:by[s['i']])
            count['slates']+=1
            count['first_strict']+=first['strict']
            count['fresh_strict']+=latest['strict']
            gain=int(latest['strict'])-int(first['strict'])
            count['win']+=gain>0
            count['loss']+=gain<0
            worlds[z['world']]+=gain
    expected=active['summary']['multi_overall']
    for k in ('slates','first_strict','fresh_strict','win','loss'):verify(count[k]==expected[k])
    verify(len(worlds)==24 and sum(v<0 for v in worlds.values())==4)
    verify(ours==proposed['changes']and len(ours)==585 and count['loss_issuer']==61)
    delays=[]
    for k,v in appearances['original'].items():
        delays.append(appearances['shadow'][k][0]-v[0])

    verify(appearances['original'].keys()==appearances['shadow'].keys()and len(delays)==168)
    verify(len(issuers['shadow'])==104 and issuers['original']==issuers['shadow'])
    verify(count['original']==4049 and count['shadow']==4634)
    return dict(timing=count,world_losses=sum(v<0 for v in worlds.values()),
                earliest=sum(d<0 for d in delays),later=sum(d>0 for d in delays),
                total_delay=sum(delays),min_delay=min(delays),max_delay=max(delays))
def checks():
    sample=simple(G/'briefings-01.json','f85ab227f323628fb61fa98c42ff07791ae104c1acc16403d3f0d18dec5e7c5c')
    verify(len(sample)==8 and all(set(v)=={'finding','limitation','action','test','next','source'}for v in sample.values()))
    return dict(pricing=pair_checks(),queue=check_diagnostics())
if __name__=='__main__':print(checks())
