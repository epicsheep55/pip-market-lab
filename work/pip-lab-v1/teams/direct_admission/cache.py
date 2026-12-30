"""Synthetic expiry probe for the version-five source. No imports of study or app modules."""
import hashlib
import json
import runpy
import sys
from pathlib import Path
from types import MappingProxyType

HERE=Path(__file__).resolve().parent


def run():
    tools=runpy.run_path(str(HERE/'check.py'))
    assert hashlib.sha256((HERE/'Evidence.json').read_bytes()).hexdigest()=='d3a95147fae8286c04cf3050afec58291101efae668534b71ea623dc51bc3eb9'
    proof=json.loads((HERE/'Evidence.json').read_bytes())
    assert proof['checker_sha256']==hashlib.sha256((HERE/'check.py').read_bytes()).hexdigest()
    fn=tools['definitions']
    fn.__globals__['__name__']=__name__
    e=fn()
    assert all(proof['source_sha256'][n]==v for n,v in tools['hashes'].items())
    # Only invention at source is a single direct anchor. No provider has been contacted.
    T=tools['T']
    M=tools['M']
    near=tools['anchor_row'](createTime=(T-8*86400)*1000,migrateTime=(T-7*86400+1)*1000)
    new=tools['anchor_row'](tools['X'],migrateTime=(T-599)*1000)
    calls=[]
    async def panel(_client,i):
        if i!=3:return [],'',0
        calls.append(elapsed)
        return ([near,new],'',0) if len(calls)==1 else ([], 'unavailable',0)
    e.asyncio.Lock=tools['NoIO']
    env=dict(vars(e),_panel=panel,_cache={},MappingProxyType=MappingProxyType)
    tools['extract'](tools['P'],'_Cache _CACHE_SECONDS _USDC_SECONDS market_context',env)
    rows=[]
    client=object()
    for elapsed in (0,1,2,181,359,360,361):
        e.time.time=lambda:T+elapsed
        e.time.monotonic=lambda:100+elapsed
        current=tools['synchronously'](env['market_context'](client))
        pool=e._context_ids(current,set(),{},T+elapsed)
        fresh=e._usdc_leads([near,new],T+elapsed)
        rows.append(dict(seconds=elapsed,older_still_selected=M in pool,older_if_reparsed=M in fresh,
                         younger_selected=tools['X'] in pool,younger_if_reparsed=tools['X'] in fresh))
    assert calls==[0,361] and all(r['older_still_selected']==(r['seconds']<360) for r in rows)
    assert all(r['older_if_reparsed']==(r['seconds']<=1) for r in rows)
    assert all(r['younger_if_reparsed']==(r['seconds']>=1) and not r['younger_selected'] for r in rows)
    return dict(scope='synthetic discovery IDs only, no price or vote',rows=rows,
                synthetic_anchor_panel_at=calls,checker=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                context_sha256=tools['hashes'][tools['P']])


if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and __debug__ and sys.version_info[:2]==(3,12)
    b=(json.dumps(run(),sort_keys=True,indent=2)+'\n').encode()
    target=HERE/'Cache.json'
    if sys.argv[1:]==['--record']:
        with target.open('xb')as f:f.write(b)
    else:assert len(sys.argv)==1
    assert target.read_bytes()==b
    print('PASS',hashlib.sha256(b).hexdigest())
