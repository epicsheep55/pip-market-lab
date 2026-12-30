"""Frozen public market replay for the first 176 complete scans. No network."""
from market_snapshot import *
from agents.strength import marks, usable
import importlib.util

LAST=CYCLE+175
SNAPSHOT=ROOT/'price-timing-inputs.json'
file=ROOT.parent/'pip-strength-preview'/'agents'/'strength.py'
require(checksum(file)=='47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036','Preview changed')
spec=importlib.util.spec_from_file_location('preview_strength',file)
v=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=v
spec.loader.exec_module(v)

def proof():
    entries=[]
    def observe(r,c,h,d,row):
        if r['cycle']>LAST:return
        ctx=SimpleNamespace(token=c,market=h,now=h.current.at,reference_only=False)
        preview=v.History(v.point(c,h.current.cycle,h.current.at),h.previous,h.flagged,h.verified)
        alt=SimpleNamespace(token=c,market=preview,now=h.current.at,reference_only=False)
        old=next(x for x in d.votes if x['agent']=='X_SENTIMENT')
        new=v.strength(alt)
        if old!=new:
            require(old["confidence"]==0 and old["vote"]=="NO","Earlier measurement changed")
        updated=tally([new if x['agent']=='X_SENTIMENT'else x for x in d.votes])
        end=h.current.observed_at
        group_now=marks(h)if usable(ctx)else{}
        pts=sorted([[end-stamp,prices[0]]for stamp,prices in group_now.items() if end-stamp<=1200])
        entries.append(dict(cycle=r['cycle'],key=sha(row),points=pts,
                 prior=old["confidence"]>0,staged=new["confidence"]>0,
                 staged_yes=new["vote"]=="YES",staged_pass=qualified(updated)))
    xs=capture([],observe)
    known=[x for x in xs if x['cycle']<=LAST]
    require(len(known)==len(entries)==528,'Earlier coverage incomplete')
    sample=dict(first=CYCLE,last=LAST,check=sha(known),records=entries)
    if not SNAPSHOT.exists():
        with SNAPSHOT.open('xb')as f:f.write(json.dumps(sample,allow_nan=False,sort_keys=True).encode())
    require(json.loads(SNAPSHOT.read_bytes())==sample,'Inputs changed')

def check(rows):
    sample=json.loads(SNAPSHOT.read_bytes())
    by={sha(x):x for x in rows if x['cycle']<=LAST}
    require(len(by)==len(sample['records'])==528 and sha(list(by.values()))==sample['check'],'Sample mismatch')
    require(set(by)=={x['key']for x in sample['records']},'Review coverage')
    counts=Counter()
    changes=[]
    for x in sample['records']:
        r=by[x['key']]
        points=dict(x['points'])
        valid=[(m,a)for m in points for a in points if 300<=m<=600 and 300<=a-m<=600]if 0 in points else []
        require(x['staged']==bool(valid),'Incomplete window search')
        require(x['prior']==('X_SENTIMENT'in r['reached']),'Inconsistent baseline')
        if x['prior']:counts['measured']+=1
        if valid:
            m,a=min(valid)
            prices=[D(str(points[t]))for t in [a,m,0]]
            first,mid,last=prices
            good=first<mid<last and first*D('1.01')<=last<=first*D('1.12')
            require(good==x['staged_yes'],'Newer window mismatch')
        actual=set(r['yes'])
        if x['prior']:require(x['staged'] and x['staged_yes']==('X_SENTIMENT'in actual),'Old measurement changed')
        if not x['prior'] and x['staged']:
            after=actual|({'X_SENTIMENT'}if x['staged_yes']else set())
            added=after!=actual
            counts['new_measurement']+=1
            counts['new_yes']+=int(added)
            counts['new_pass']+=int(bool(added and not full(r)and x['staged_pass']))
            changes.append([r['cycle'],r['symbol'],len(actual),len(after),bool(clear(r)),round(float(last/first-1)*100,3)])
    return dict(counts),changes

if __name__=='__main__':
    if sys.argv[1:]==['--record']:proof()
    print(check(read_previous()))
