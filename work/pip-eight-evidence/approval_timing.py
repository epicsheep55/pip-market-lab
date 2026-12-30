"""Count a small allowlist of public-facing wallet status categories. No account queries.
Timestamps can suggest a match to a scanner decision but cannot prove a transaction.
"""
from pathlib import Path
from collections import Counter
import json,sys,math,time
import native as n
from native import ok
import wallet_votes as w
CODES={'Buy route blocked. Estimated impact above 1%.':'buy',
       'Sell route blocked. Estimated impact above 1%.':'sale',
       'Route differs too far from the market quote':'market',
       'Entry price moved after voting':'market',
       'Return route would recover less than 95% after network fees':'recovery',
       'Rent and fees could immediately trigger the 15% hard stop':'initial_stop',
       'Submitted. New orders paused until final confirmation.':'submission'}
def notices(state,first,through):
    file=state/'execution.jsonl'
    if not file.exists():return []
    ok(file.resolve()==file and file.is_file()and 0<=file.stat().st_size<=9000000,'unexpected status log')
    raw=file.read_bytes()
    records=[]
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b'\n'):continue
        v=json.loads(line)
        t=v['at']
        if not first<=t<=through or v.get('message')not in CODES:continue
        records.append((t,CODES[v['message']]))
    return records
def count(points,events,through):
    z=Counter()
    for i,t in enumerate(points):
        ok(math.isfinite(t)and t<=through and (not i or points[i-1]<=t),'not ordered')
        candidates=[(s,kind)for s,kind in events if t<=s<=min(through,t+30)]
        ambiguous=any(sum(0<=at-d<=30 for d in points)>1 for at,k in candidates)
        if len(candidates)>1 or ambiguous:z['unclear']+=1
        elif candidates:z[candidates[0][1]]+=1
        elif through<t+30:z['waiting']+=1
        else:z['none']+=1
    out={k:z[k]for k in ('buy','sale','market','recovery','initial_stop','submission','none','waiting','unclear')}
    ok(sum(out.values())==len(points),'classification')
    return out
def eligible(j):
    w.report(j)
    f=f'wallet-votes-{j}.json'
    return [r['t']for r in n.read(f)['rows']if r['approved']and r['good']and r['market'] and not r['watch']],n.hashes([f,'approval_timing.py'])
def capture(j):
    ok(j in (2,3,4),'stage')
    pts,files=eligible(j)
    last=w.inputs(j)[0]['through']
    events=notices(w.p.STATE,w.p.START,last)
    doc=count(pts,events,last)
    print(n.write(f'approval-timing-{j}.json',dict(files=files,through=last,events=events,summary=doc)))
    print(doc)
def report(j):
    if j==1:return None
    x=n.read(f'approval-timing-{j}.json');pts,files=eligible(j)
    ok(x['files']==files and x['through']==w.inputs(j)[0]['through'] and count(pts,x['events'],x['through'])==x['summary'],'timing mismatch')
    return x['summary']
if __name__=='__main__':capture(int(sys.argv[1]))

