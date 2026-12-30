"""Offline verification of public archived payloads. No user files or wallet data."""
from common import *
import asyncio,ast
APP=HERE.parents[2]/'pip-report-reader'
BASE=HERE.parents[2]/'pip-marks/data/feeds.py'
ARCHIVE=HERE.parent/'access/risk_data'
SRC='7cba5df4f2b48717f754583ec16cae2cb530ac48980f134df6d5a9211c439b87'
IDX='39fd885b904b9e91664a93e3bf9e5a63a7c758e7acc0dcf9271d6253da5c50e2'
def tree(code):
    return {node.name:ast.dump(node)for node in ast.parse(code).body if isinstance(node,ast.FunctionDef)}
def confirm():
    code=raw(APP/'data/feeds.py')
    need(sha(code)==SRC and sha(raw(BASE))=='4ace39bffef0a2b01b94e6648cb7c6b198073fcad8f16adc24bad242e5ed161a')
    current,previous=tree(code),tree(raw(BASE))
    need(all(current[k]==previous[k] for k in previous) and '_audit'in previous)
    index=raw(ARCHIVE/'index.json');need(sha(index)==IDX)
    return read(index)
async def run():
    archived=confirm()
    sys.path.insert(0,str(APP))
    from data import feeds as f
    need(Path(f.__file__).resolve()==APP/'data/feeds.py')
    out={}
    for rec in archived:
        label=rec['label'];need(label in ('RAY','PYTH','JUP')and rec['state']=='200')
        body=raw(ARCHIVE/(label+'.json'),4_000_000);need(sha(body)==rec['digest'])
        doc=read(body);mint=doc['mint'];need(addr(mint))
        hits=[]
        async def provide(req):
            need(req.method=='GET'and str(req.url)==f.RUG+'/'+mint+'/report')
            hits.append(True);return httpx.Response(200,content=body)
        parser=object.__new__(f.MarketFeeds);parser.cooldown={}
        async with httpx.AsyncClient(transport=httpx.MockTransport(provide),trust_env=False)as c:
            parser.client=c
            val,stamp,status=await parser._fetch(f.RUG+'/'+mint+'/report',600)
        need(status=='OK'and hits==[True]and val==doc)
        ids=Counter(m['pubkey']for m in doc['markets'])
        n,fail,locks=0,0,0
        for p in doc['markets']:
            if not addr(p['pubkey'])or ids[p['pubkey']]!=1:continue
            if mint not in (p['mintA'],p['mintB']) or not (U in (p['mintA'],p['mintB']) or W in (p['mintA'],p['mintB'])):continue
            candidate=f.Candidate(mint=mint,pair=p['pubkey'],price=1,symbol=label,observed_at=stamp)
            a=f._audit(candidate,val,stamp)
            need(a==f._audit(candidate,doc,stamp))
            n+=1;fail+=a.top10_pct is not None and a.top10_pct>40
            locks+=a.lp_locked_pct is not None
        need(n>0 and fail==n,'ownership result')
        out[label]=dict(decoded=True,old_cap_too_small=len(body)>2_000_000,size=len(body),report=rec['digest'],markets=len(doc['markets']),compared=n,exceed_ten=fail,lock_known=locks)
    return dict(source=SRC,inventory=IDX,results=out)
if __name__=='__main__':
    d=asyncio.run(run());f=HERE/'Strict-samples.json'
    if not f.exists():save(f,d)
    need(raw(f)==dump(d));print(sha(dump(d)))
    for k,v in d['results'].items():print(k,v['size'],v['compared'],v['exceed_ten'])
