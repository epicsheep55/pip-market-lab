"""Construct the watchlist only from the already saved and reviewed original snapshots."""
from pathlib import Path
import json,hashlib,sys,time
import measure as m
from measure import need,DAY,KEYS
ROOT=Path(__file__).resolve().parent
SRC=ROOT.parents[2]/'pip-market-qa'
SPOT=SRC.parent/'pip-markets/data/spot_public.py'
def get(p):
    need(p.resolve()==p and p.is_file()and not p.is_symlink()and p.stat().st_size<=18000000)
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def emit(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def parse(b):
    def clean(seq):
        d={}
        for k,v in seq:
            need(k not in d);d[k]=v
        return d
    return json.loads(b,object_pairs_hook=clean,parse_constant=lambda c:need(False))
def save(p,obj):
    need(p.resolve()==p and not p.exists()and not p.is_symlink())
    buf=emit(obj)
    with p.open('xb')as f:f.write(buf)
    need(get(p)==buf)
    return sha(buf)
def imports():
    need(sha(get(SPOT))=='b0aafd1de7e6e921de4442b35931f2e7340cbc4b039b29859f2dc444c558157b')
    need(sha(get(SRC/'tomorrow.py'))=='b2609b4f2d369e1ad5105d2a58465082f64a8db7b77d8c647ca8cf1c5cd43f97')
    sys.path.insert(0,str(SRC));import tomorrow as t
    need(Path(t.__file__).resolve()==SRC/'tomorrow.py'and Path(sys.modules['data.spot_public'].__file__).resolve()==SPOT)
    need(sha(get(t.LOCK))=='4adad32c548605870b61f83fb3a0129f5c80955ebbdff0b656d3a56a59dc5dcf')
    t.verify()
    return t
def part(q):return {k:q[k]for k in ('bid','ask','at')}
def fixed():
    t=imports()
    hashes={'screen':'2215081fb9ae737aa3911db93b367de9486232e836260c27ff6daa2838bbfbaf',
            'pilot':'5b45385fef8d3ecd43a3c127b837f4c0fb514a2a6807a7c628c6b39eb3dd1a47'}
    out={}
    for name,pin in hashes.items():
        buf=get(SRC/f'following-{name}.json');need(sha(buf)==pin)
        z=parse(buf);at,old=t.identity(name)
        need(z['status']=='read'and z['key']==name and z['identity']==sha(get(t.LOCK)) and z['retrieved']<=at+DAY+180)
        rows=[]
        for q in old:
            if len(q['votes'])!=12:continue
            y=z['quotes'][q['symbol']]
            need(t.valid(y,at,z['retrieved']))
            rows.append(dict(symbol=q['symbol'],base=q['base'],quote=q['quote'],team=q['team'],
                    minimum=q['min_order'],previous=part(q),start=part(y)))
        out[name]=dict(rows=sorted(rows,key=lambda r:r['symbol']),opening=z['retrieved'])
    m.validate(out)
    return out
if __name__=='__main__':
    b=fixed();q=m.report(b,{k:{}for k in KEYS})
    print(sha(emit(b)),q['higher'],len(q['links']))
    for k in KEYS:print(k,b[k]['opening']+DAY,len(b[k]['rows']))
