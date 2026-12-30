"""Read only the authenticated projected fields. Keep assets and pools in memory."""
import sys
from pathlib import Path
from collections import namedtuple,Counter
from itertools import groupby
sys.path.insert(0,str(Path(__file__).resolve().parent))
from columns import *
PIN='5ccd4e710462e7fccdbd6fe618f2c01ad0f1b08a80064295038fe1df7d31859b'
DATA='ebbcb61bfbe58599f793d34de8c8bae8a8ca0cecc635d5214b5f49086ef5a45f'
PLAN='22d7c99fc48f0794c8a197434e36372c20c1d9b03138a10299a56345fba7fe24'
SOL='So11111111111111111111111111111111111111112'
START,STOP=1792106100,1792108800
T,D=(namedtuple(k,COLUMNS[k])for k in ('t','d'))
def audit():
    ck(sha((HERE/'Plan.md').read_bytes())==PLAN)
    ck(sha((HERE/'Projection.json').read_bytes())==PIN==sha(encode(prepare())))
    ck(sha((HERE/'Inputs.json').read_bytes())==DATA==sha(encode(fetch(PIN))))
def rows(k):
    make=T if k=='t'else D
    for t in read(k):
        for batch in t.to_batches(max_chunksize=4096):
            yield from map(make._make,zip(*(c.to_pylist()for c in batch.columns),strict=True))
def key(v):return v.slot,v.idx,v.seq
def ordered(k,counters):
    prior=None
    for v in rows(k):
        q=key(v)
        if k=='t':q=v.ts,v.slot,v.idx,v.failed,v.seq
        ck(prior is None or prior<q,'duplicate or reversed '+k)
        prior=q
        counters['projected_'+k]+=1
        yield v
def joined(t,d,c):
    d=iter(d);now=next(d)
    first=lo=None
    end=None
    for v in t:
        ck(v.venue in ('curve','pumpswap')and type(v.failed)is bool)
        ck(0<=v.slot and v.idx>=0 and v.seq>=0)
        if lo is None:lo=v.ts
        if v.ts<START:c['earlier_t']+=1;continue
        ck(START<=v.ts<STOP,'time')
        end=v.ts
        if first is None:
            first=v.ts
            ck(now.slot<v.slot and first==START,'left edge')
            while now.slot<v.slot:
                c['earlier_d']+=1
                now=next(d)
        c['attempts']+=1
        c[v.venue+('_failed'if v.failed else '_landed')]+=1
        if v.failed:
            ck(v.pool is None and v.migration_pool is None)
            yield v,None
        else:
            ck(now is not None and key(now)==key(v) and now.venue==v.venue,'detail key')
            c['matched']+=1
            yield v,now
            now=next(d,None)
    ck(lo<START and end==STOP-1 and now is None,'cutoff')
    ck(c['attempts']+c['earlier_t']==c['projected_t'])
    ck(c['matched']+c['earlier_d']==c['projected_d'])
def feed(c):
    audit()
    yield from joined(ordered('t',c),ordered('d',c),c)
def canon(t,d):
    if t.failed:return 'failure'
    if t.venue!='pumpswap':return 'curve'
    if t.migration_pool is not True:return 'other_pool'
    if not t.pool or not t.mint or t.pool_base_mint!=t.mint or t.pool_quote_mint!=SOL:return 'unbound'
    if min(d.r1_exact,d.r2_exact,d.r2_exact+d.r3_exact)<=0:return 'empty'
    return 'kept'
def txs(events):
    last=None
    for tx,group in groupby(events,key=lambda v:(v[0].slot,v[0].idx)):
        ck(last is None or tx>last,'transaction ordering')
        last=tx
        records=list(group)
        ck(len({i.ts for i,_ in records})==1)
        yield records
if __name__=='__main__':
    c=Counter()
    n=Counter()
    for pairs in txs(feed(c)):
        for v,d in pairs:n[canon(v,d)]+=1
    print(c,n)
