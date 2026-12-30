"""Offline public-source probes. Execute whitelisted declarations only, never start the app."""
from __future__ import annotations
import ast,hashlib,json,math,re,sys
from dataclasses import dataclass,field,replace
from decimal import Decimal,localcontext
from pathlib import Path
from types import SimpleNamespace as N,MappingProxyType
from typing import NamedTuple

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
BASE=LAB/'entry_clock/boundary3/scratch'
AFTER=LAB/'teams/discovery_repair/scratch'
OLD=LAB/'teams/direct_admission'
T=1_800_000_000
M,Q,U,W,R,Z=(c*32 for c in 'abcdef')
P='data/public_context.py'
F='data/feeds.py'
J='data/jupiter_leads.py'
D='data/direct_pools.py'
sha=lambda b:hashlib.sha256(b).hexdigest()
def limit(event,args):
    if event in {'socket.connect','socket.getaddrinfo','subprocess.Popen','os.system','os.startfile'}:raise AssertionError(event)
    if event=='open' and isinstance(args[0],str):
        p=Path(args[0]).absolute()
        if p.is_relative_to(LAB):
            assert any(p.is_relative_to(q)for q in (BASE,AFTER,OLD,HERE)) or p in (AFTER.parent/'Plan.md',AFTER.parent/'Design.json'),p
            if p.parent!=HERE:
                assert p.suffix in ('.py','.json','.md') and p.is_file() and p.resolve()==p
                assert not any(x in (args[1]or '')for x in 'wax+')
sys.addaudithook(limit)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__

async def gathered(*pending):return [await task for task in pending]
class Null:
    def __init__(self,*args):pass
    async def __aenter__(self):return self
    async def __aexit__(self,*args):return False
async def context(client):return client
def never(*args,**kw):raise AssertionError('Unexpected fetch or side effect')
def sync(awaitable):
    try:awaitable.send(None)
    except StopIteration as done:return done.value
    raise AssertionError('unexpected I/O or scheduling')
def canonical(candidate):
    return (candidate.mint==M and candidate.dex_id=='pumpswap' and candidate.pair==Q and candidate.quote_mint in (U,W))
def source(path,name):
    file=path/name
    if path==AFTER and not file.is_file():file=BASE/name
    assert file.resolve()==file and file.suffix=='.py'
    return file.read_bytes()
def extract(root,name,selected,scope,methods=()):
    tree=ast.parse(source(root,name),filename=name)
    selected=set(selected.split())
    subset=[]
    for node in tree.body:
        key=getattr(node,'name',None)
        if isinstance(node,ast.Assign) and len(node.targets)==1:key=getattr(node.targets[0],'id',None)
        if key not in selected:continue
        if key=='MarketFeeds':
            node.body=[m for m in node.body if getattr(m,'name',None) in methods]
            assert set(m.name for m in node.body)==set(methods)
        subset.append(node);selected.remove(key)
    assert not selected,(name,selected)
    block=ast.Module(body=subset,type_ignores=[])
    assert not any(isinstance(node,(ast.Import,ast.ImportFrom))for node in ast.walk(block))
    exec(compile(block,name,'exec'),scope)
def load(root):
    clock=N(time=lambda:T,monotonic=lambda:100)
    scope=dict(__name__=__name__,NamedTuple=NamedTuple,math=math,re=re,Decimal=Decimal,localcontext=localcontext,
               field=field,dataclass=dataclass,replace=replace,USDC=U,WSOL=W,SKIP={U,W},time=clock,
               mint_address=lambda x:type(x)is str and len(x)==32,_pubkey=lambda x:x if type(x)is str and len(x)==32 and x not in (U,W)else '',
               token_links=lambda _: {},canonical_pump_address=canonical,market_context=context,
               asyncio=N(gather=gathered,timeout=Null,Lock=Null),MappingProxyType=MappingProxyType,
               record_volume=lambda *args:None)
    extract(root,'agents/common.py','fresh number',scope)
    extract(root,'agents/proof.py','count',scope)
    extract(root,'core/models.py','Candidate MAX_AGE',scope)
    extract(root,'agents/market.py','turnover_multiple entry_signal ENTRY_READY',scope)
    extract(root,'data/review_memory.py','directional_counts measured_surge',scope)
    extract(root,P,'_SOL _CACHE_SECONDS _USDC_SECONDS _obj _index _stamp _value _usdc_leads _leads PublicContext _activity _flow_rank _flow_ids _Cache',scope)
    extract(root,F,'WATCH_TTL WATCH_CAP WATCH_INTERVAL WATCH_BATCH MINT _address _num _count _map '
         '_rows _PricedPool _candidate _priced_pool _deepest_quotes _rank _watch_snapshot _active_total '
         '_active_pool _entry_hint _directional _flow_lead _warming_lead _flow_size _trade_room '
         '_cost_hint fee_room _lower_cost_pump _shortlist _context_ids _update_quiet _WatchedPool '
         'MarketFeeds',scope,'_market _watch_due _watch_quotes _flow_mints _flow_matches _warm_flow'.split())
    j=dict(scope,PROGRAMS={'original','extension'})
    r=dict(scope,TOKEN_PROGRAM='original',_PROGRAMS=('ray',))
    extract(root,J,'_TTL _BATCH _both_sides _rank lead_ids _market _usable Listing',j)
    extract(root,D,'_TIMEOUT _TTL _LIMIT _asset pool_groups Listing',r)
    scope.update(Pop=j['Listing'],Ray=r['Listing'],jupiter_leads=N(**j),direct_pools=N(**r),
                 _jupiter_market=j['_market'],_jupiter_usable=j['_usable'])
    return N(root=root,**scope)

def anchor(age_ms=600000,skew=0):
    migration=T*1000-age_ms
    return dict(chainId='CT_501',protocol=1001,contractAddress=M,pairAnchorAddress=U,
                migrateStatus=1,liquidity='25000',createTime=migration+skew,migrateTime=migration)
def clock_checks(e):
    accepts=lambda now,row:e._usdc_leads([row],now)==(M,)
    week=604800000
    a=[accepts(T,anchor(600000-ms,-1))for ms in range(1,1000)]
    b=[accepts(T,anchor(600000,ms))for ms in range(1,1000)]
    c=[accepts(T+ms/1000,anchor(week-ms,-1))for ms in range(1000)]
    d=[accepts(T+ms/1000,anchor(week-ms+1,-1))for ms in range(1000)]
    m=[accepts(T+ms/1000,anchor(600000-ms,-1))for ms in range(1000)]
    n=[accepts(T+ms/1000,anchor(600000-ms-1,-1))for ms in range(1000)]
    invalid=[]
    for key,value in [('migrateTime',True),('migrateTime',0),('migrateTime',1.8e12),('createTime',None),
                      ('migrateTime',T*1000+1),('liquidity','24999.99999999999999'),('protocol','1001'),
                      ('migrateStatus',True),('pairAnchorAddress',W),('chainId','wrong')]:
        invalid.append(accepts(T,anchor()|{key:value}))
    assert not any(invalid) and accepts(T,anchor()) and not e._usdc_leads([anchor(),anchor()],T)
    return dict(early_accepted=sum(a),reversed_accepted=sum(b),exact_week_accepted=sum(c),
                one_millisecond_late_accepted=sum(d),invalid_accepted=sum(invalid),
                exact_600_seconds_accepted=sum(m),one_millisecond_early_accepted=sum(n))
def cache_probe(e):
    state=N(elapsed=0)
    e.time.time=lambda:T+state.elapsed
    e.time.monotonic=lambda:100+state.elapsed
    called=[]
    async def panel(client,i):
        if i==3:
            called.append(state.elapsed)
            return [anchor(604799000,-1)],'',0
        return [],'',0
    scope=dict(vars(e),_panel=panel,_cache={})
    extract(e.root,P,'market_context',scope)
    entries=[]
    client=object()
    for sec in [0,1,1.001,2,179,180,181,359,360]:
        state.elapsed=sec
        cached=sync(scope['market_context'](client))
        selected=M in e._context_ids(cached,set(),{},T+sec)
        current=M in e._usdc_leads([anchor(604799000,-1)],T+sec)
        entries.append([sec,selected,current])
    return dict(panel_seconds=called,columns=['elapsed_s','selected_from_cache','valid_if_rechecked'],rows=entries)

def fake(e,kind):
    c=e.Candidate(mint=M,symbol='Synthetic',pair=Q,price=1.,observed_at=T,dex_id='pumpswap',
                  quote_mint=U,liquidity_usd=30000,age_minutes=65,volume_5m=3400,volume_1h=10000,
                  buys_5m=13,sells_5m=7,change_5m=3,change_1h=4)
    edits={'valid':{},'wrong_pool':dict(pair=Z),'wrong_venue':dict(dex_id='other'),
           'wrong_quote':dict(quote_mint=Z),'wrong_mint':dict(mint=Z),'stale':dict(observed_at=T-e.MAX_AGE-.01),
           'future':dict(observed_at=T+.01),'thin':dict(liquidity_usd=24999.99),'young':dict(age_minutes=9.99),
           'quiet':dict(volume_5m=900),'one_side':dict(sells_5m=0),'weak':dict(buys_5m=6,sells_5m=14),
           'ray_exact':dict(pair=R,dex_id='raydium'),'ray_wrong':dict(pair=Q,dex_id='raydium'),
           'ray_wrong_quote':dict(pair=R,dex_id='raydium',quote_mint=W),'inactive':dict(price=0.),
           'wrong_source':dict(source='demo'),'wsol':dict(quote_mint=W),'exact_age':dict(observed_at=T-e.MAX_AGE)}
    return replace(c,**edits[kind])
def listings(ids):
    alphabet='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    return tuple('N'*30+alphabet[k//58]+alphabet[k%58]for k in range(ids))
async def market(e,*,popular=0,flow=0,kind='valid',ray='primary',life='current',held=False,
                 funded=True,regular=False,caller_held=False,watched=False,other_primary=0):
    tick=N(mono=100,wall=T)
    e.time.time=lambda:tick.wall
    e.time.monotonic=lambda:tick.mono
    indexed=lambda n:listings(n-1)+(M,) if n else ()
    flowids=indexed(flow)
    cfg=e.PublicContext(_expires=102 if life in ('flow','both','after_flow') else 245,
                        flow_ids=flowids[:30],_flow_reserve=flowids[30:])
    p=e.Pop(ids=indexed(popular) if funded and not (held or caller_held) else (),
            at=T-298 if life=='j_wall' else T,until=102 if life in ('j','both','after_j') else 200)
    d=e.Ray(ids=tuple((name,'P'+name[1:])for name in listings(other_primary))+(((M,R),) if ray=='primary'else ()),
            extra=((M,R),) if ray=='extra'else (),at=T,
            until=102 if life in ('ray','after_ray') else (100 if life=='already'else 200))
    async def buffered(*pending):
        values=await gathered(*pending)
        if life.startswith('after_') and tick.mono==101:tick.mono=102
        return values
    e.asyncio.gather=buffered
    schedule=[]
    async def profiles(key):
        schedule.append(key)
        return ([M] if key=='profiles' and regular else []),'ok'
    async def gecko(key):
        schedule.append(key);return {},'ok'
    def fixed(source,label):
        async def discover(fetch,enabled):
            schedule.append(label);return source
        return N(discover=discover)
    batches=[]
    shown=[]
    async def quote(mints,**kwargs):
        batches.append(tuple(mints))
        assert 1<=len(mints)<=30
        if M not in mints:return {},'empty'
        tick.mono=101 if life.startswith('after_')else 102
        if life=='j_wall':tick.wall=T+2
        if life=='clock_reverse':tick.wall=T-1
        if kind=='missing':return {},'missing'
        if kind=='timeout':raise TimeoutError()
        if kind=='deeper_invalid':
            def pool(pair,depth,dex):
                return dict(chainId='solana',baseToken={'address':M},pairAddress=pair,quoteToken={'address':U},
                  priceUsd='1',dexId=dex,pairCreatedAt=(T-3600)*1000,liquidity={'usd':depth},
                  txns={'m5':{'buys':13,'sells':7}},volume={'m5':3400,'h1':10000},priceChange={'m5':3,'h1':4})
            c=e._deepest_quotes([pool(Q,30000,'pumpswap'),pool(Z,30001,'other')],mints,T)[M]
            assert c.pair==Z
        else:c=fake(e,kind)
        shown.append(c)
        return {M:c},'ok'
    obj=e.MarketFeeds()
    obj.client=cfg;obj.scan_epoch=None;obj._resting_reviews={};obj._quiet_leads={};obj._watched={}
    obj._watch_poll=None;obj.launches=N(due=lambda *args:[],pending=());obj._discover=profiles;obj._gecko=gecko
    obj._direct=fixed(d,'direct');obj._popular=fixed(p,'popular');obj.direct_enabled=True
    obj._fetch=never;obj._jupiter_ids=never;obj._quotes=quote;obj.funded_search=funded;obj.search_sol_price=60;obj.reviewed={}
    if watched:obj._watched[M]=e._WatchedPool((Q,'pumpswap',U),T-1499,T-100,T-95)
    quotes,status=await obj._market([M] if held else ([Z]if caller_held else []))
    assert all(c in shown for c in quotes.values())
    requests=[s for b in batches for s in b]
    assert len(requests)==len(set(requests)),batches
    return dict(forwarded=M in quotes,watched=M in obj._watched,warming=M in obj._watched and obj._watched[M].warming_only,
                fetches=len(batches),mint_priced=requests.count(M),
                listed_at=obj._watched[M].listed_at-T if M in obj._watched else None,
                batch_sha256=sha(json.dumps([schedule,batches]).encode()))
