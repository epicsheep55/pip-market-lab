"""Three deterministic questions on frozen public observations, with no connection to Pip."""
from __future__ import annotations
from collections import defaultdict,deque,Counter
import time,math,sys
import native as n
from native import ROOT,H,S,stamp,read,write,ok
START=stamp('2026-12-25T16:15')
END=stamp('2026-12-26T12')
KEYS=['Council.md','council.py','test_council.py','pre-replay.json','Replay.md','replay.py','replay-frozen.json']
LOCK='council-forward-lock.json'
VETO={'RUG_GUARD','MACRO_CHIEF'}
ALWAYS=VETO|{'POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER','MIGRATION','DEV_WATCHER','LIQUIDITY_WARDEN'}
ROSTER=ALWAYS|{'WHALE_TRACKER','VOLUME_ANALYST','TG_SCANNER','X_SENTIMENT'}
def freeze():
    ok(not (ROOT/LOCK).exists()and time.time()<START,'start')
    print(write(LOCK,dict(at=time.time(),files=n.hashes(KEYS))))
def check():
    v=read(LOCK)
    ok(v['at']<START and v['files']==n.hashes(KEYS),'rule changes')
def previous(past,r):
    # Drop duplicate source snapshots and within-scan peers even if processed earlier.
    seen=defaultdict(set);x=[]
    for a in reversed(past):
        if a['cycle']>=r['cycle'] or a['obs']>=r['obs'] or a['t']>=r['t']:continue
        k=a['pool']
        if a['obs'] in seen[k]:continue
        seen[k].add(a['obs']);x.append(a)
    return sorted(x,key=lambda a:a['obs'],reverse=True)
def extra(past,r):
    t=r['obs']
    prev=previous(past,r)
    own=[a for a in prev if a['pool']==r['pool'] and a['token']==r['token'] and t-a['obs']<=H/2]
    if (len(own)<2 or own[0]['obs']-own[-1]['obs']<S or
        not any(a['cycle']!=b['cycle']and abs(a['obs']-b['obs'])>=S for a in own for b in own)):
        continuity=None
    else:continuity=r['p']>=.9*max(a['p']for a in own)
    peers={}
    for a in prev:
        if a['token']==r['token'] or t-a['obs']>2*S:continue
        peers.setdefault(a['token'],a)
    signs=[]
    for k,a in peers.items():
        b=next((p for p in prev if p['pool']==a['pool'] and p['token']==k and
                p['cycle']<a['cycle'] and 2*S<=a['obs']-p['obs']<=6*S),None)
        if b is not None:signs.append(a['p']>=b['p'])
    breadth=sum(signs)*2>len(signs)if len(signs)>=5 else None
    got=r['prices'][0]
    if got is not None:
        ok(type(got['fits'])is bool and got['fits']==(got['room']>0)and 420000<=got['principal']<=800000 and
           math.isfinite(got['hurdle'])and got['hurdle']>0,'entry costs')
    return (None if got is None else got['fits'],breadth,continuity),len(signs)
def vote(r,answers):
    votes=r['votes'];yes=set(votes)
    ok(yes<=ROSTER and len(votes)==len(yes)and (not r['approved']or (r['good']and len(yes)>=10 and ALWAYS<=yes and r['both'])),'invalid founding ballot')
    ok(len(answers)==3 and all(v is True or v is False or v is None for v in answers),'decision')
    base=(r['good']and r['approved']and r['exact']and r['both']and ALWAYS<=yes and len(yes)>=10)
    econ=base and answers[0]is True
    return bool(base),bool(econ),bool(econ and len(yes)+sum(x is True for x in answers)>=13)
def aggregate(rows,through):
    past=deque();counts=[Counter(),Counter(),Counter()]
    stages=[[]for _ in range(6)];all_rows=bad=0
    seen=set();last=-1
    index=defaultdict(list)
    for r in rows:
        ok(r['t']>=last and r['obs']<=r['t'] and 0<r['p']<math.inf,'timestamps or prices')
        last=r['t']
        key=r['token'],r['cycle']
        ok(key not in seen,'duplicate review');seen.add(key)
        if not r['good']:
            bad+=int(START<=r['t']<END)
            continue
        index[r['pool']].append(r)
        if r['t']>=END:continue
        if r['t']>=START:
            all_rows+=1
            val,k=extra(past,r)
            for z,a in zip(counts,val):z['yes'if a is True else'no'if a is False else'missing']+=1
            passed=vote(r,val)
            lead=bool(r['ideas'][0]);fits=lead and val[0]is True
            # A preliminary screen has no complete approval, so only show unanimity of extras.
            for dst,keep in zip(stages,[lead,fits,fits and all(val),*passed]):
                if keep:dst.append(r)
        past.append(r)
        while past and past[0]['t']<r['t']-2*H:past.popleft()
    stats=[]
    for level in stages:
        first={}
        for r in level:first.setdefault(r['token'],r)
        z=Counter()
        for r in first.values():
            later=next((a for a in index[r['pool']]if a['token']==r['token'] and
                       r['t']+H<=a['obs']<=r['t']+H+S and a['t']<=r['t']+H+390),None)
            if not later:
                z['waiting' if through<r['t']+H+390 else 'missing']+=1
            else:
                z['priced']+=1
                c=r['prices'][0]
                if c is not None and c['fits']:
                    z['with_hurdle']+=1
                    z['above']+=int(later['p']/r['p']-1>c['hurdle'])
        ok(sum(z[k]for k in ('priced','waiting','missing'))==len(first),'coverage')
        stats.append(dict(reviews=len(level),tokens=len(first),**{k:z[k]for k in ('priced','waiting','missing','with_hurdle','above')}))
    decisions=[{k:c[k]for k in ('yes','no','missing')}for c in counts]
    ok(all(sum(c.values())==all_rows for c in decisions),'twelve plus three')
    ok(all(stats[i]['reviews']>=stats[i+1]['reviews']for i in (0,1,3,4)),'increasing passes')
    return dict(start=START,end=END,through=through,valid=all_rows,invalid=bad,roles=decisions,stages=stats)
def main(j):
    ok(j in ('1','2','3','4'),'phase')
    check();source='replay-'+j+'.json';r=read(source)
    s=aggregate(r['rows'],r['through'])
    s['files']=n.hashes([source,LOCK])
    print(write('council-output-'+j+'.json',s),s['valid'],s['invalid'],s['roles'],[x['reviews']for x in s['stages']])
if __name__=='__main__':
    if sys.argv[1]=='freeze':freeze()
    else:main(sys.argv[1])

