"""PIP-123. Isolated AST fixture, Python 3.12 -B -I -S. Only synthetic records."""
from __future__ import annotations
import ast,asyncio,hashlib,json,math,re,sys
from collections import Counter
from dataclasses import dataclass,field,replace
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType,ModuleType,SimpleNamespace
from weakref import WeakKeyDictionary

assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
def guard(event,args):
    if event.startswith(('socket.connect','socket.getaddr','socket.bind','socket.send','os.system','os.spawn','subprocess','urllib.','http.')):
        raise PermissionError('isolated clock fixtures')
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]/'discovery_repair'/'revision2'/'scratch'
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha((HERE/'Scope.md').read_bytes())=='5b1745675f90a3b7543e4a28a00e6233a9dfdc7dbd9f0b57dfcb552e75d74770'
ARCHIVE={
    'data/public_context.py':'1b067e5c925ad55bd0851b5fe85687293aad9063edeabfcf6b16a72b3d931dc0',
    'data/feeds.py':'3dbd1e4c26d4c137f280c158f1683b0b7e1b59291f6170aed94207a2dd1343cf',
    'data/jupiter_leads.py':'767d0f4912f0c55c1bfd506d57105082401d79c9cd64c9ea452f78c869952729',
    'data/direct_pools.py':'2fbeafc7e43c58bc681351ab2355b57e9986fd23f7ffa02c6bd2cd5b211e6822',
    'data/discovery.py':'99f8231a9b95a6a28fb65c566d992a8312ab85fc2044f771068b0cf61b263d74',
    'agents/common.py':'5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1',
    'data/review_memory.py':'ce815c196977890c54b1d2a4978c81c3468b4f6aaf3ca8eb72e8148f7d304359',
    'core/models.py':'b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a',
    'agents/proof.py':'74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b'}
T=1800000000
WEEK=604800
A='a'
def id_ok(s):return type(s) is str and s not in ('','USDC','WSOL')
class Clock:
    def __init__(self):self.reset()
    def reset(self):self.now,self.tick=float(T),100.
    def move(self,wall=0,mono=None):
        self.now+=wall
        self.tick+=wall if mono is None else mono
    def time(self):return self.now
    def monotonic(self):return self.tick

def load(root):
    assert root.resolve()==root and (root==BASE or root.is_relative_to(HERE.parent))
    clock=Clock()
    assets={}
    for path,original in ARCHIVE.items():
        f=root/path
        if not f.exists():f=BASE/path
        assert f.resolve()==f
        raw=f.read_bytes()
        if root==BASE or path not in ('data/public_context.py','data/feeds.py'):
            assert sha(raw)==original,path
        assets[path]=raw
    def module(name):
        mod=ModuleType('synth_'+name)
        sys.modules[mod.__name__]=mod
        mod.__dict__.update(asyncio=asyncio,dataclass=dataclass,field=field,replace=replace,
             WeakKeyDictionary=WeakKeyDictionary,MappingProxyType=MappingProxyType,
             re=re,math=math,Decimal=Decimal,time=clock,USDC='USDC',WSOL='WSOL',
             SKIP=frozenset(('USDC','WSOL')),mint_address=id_ok,_pubkey=lambda s:s if id_ok(s) else '',
             canonical_pump_address=lambda c:c.pair=='pair-'+c.mint,
             _profile=lambda *a:None,record_volume=lambda *a:None)
        return mod
    def extract(mod,filename,names='',constants='',all_pure=False,methods=()):
        nodes=[]
        for n in ast.parse(assets[filename]).body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                if n.name=='MarketFeeds':
                    n.body=[m for m in n.body if getattr(m,'name','') in methods]
                    nodes.append(n)
                elif n.name in names.split() or (all_pure and n.name not in ('_panel','_pubkey','_profile','_backoff','_when')):
                    nodes.append(n)
            if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name):
                key=n.targets[0].id
                if key in constants.split() or (all_pure and key not in ('_BASE','_QUERIES')):
                    nodes.append(n)
        exec(compile(ast.Module(nodes,type_ignores=[]),filename,'exec'),mod.__dict__)
    pc=module('pc')
    extract(pc,'data/public_context.py',all_pure=True)
    q=module('queue')
    extract(q,'data/discovery.py','LaunchQueue','MAX_AGE MIN_AGE CAPACITY PER_SCAN')
    f=module('f')
    extract(f,'core/models.py','Candidate','MAX_AGE')
    extract(f,'agents/common.py','number fresh')
    extract(f,'agents/proof.py','count')
    extract(f,'data/review_memory.py','directional_counts')
    j=module('jup')
    d=module('ray')
    for m in (j,d):
        for k in ('Candidate','MAX_AGE','number','fresh'):setattr(m,k,getattr(f,k))
    extract(j,'data/jupiter_leads.py','Listing _usable _market _both_sides','_TTL _BATCH')
    extract(d,'data/direct_pools.py','Listing','_LIMIT _TIMEOUT _TTL')
    f._jupiter_market=j._market
    f._jupiter_usable=j._usable
    f.PublicContext=pc.PublicContext
    f.market_context=pc.market_context
    extract(f,'data/feeds.py','_count _rank _watch_snapshot _active_total _active_pool _entry_hint _directional _flow_size _context_ids _update_quiet fee_room _WatchedPool',
        'WATCH_CAP WATCH_BATCH WATCH_INTERVAL WATCH_TTL',
        methods=('_market','_watch_due','_watch_quotes','_flow_matches','_flow_mints','_warm_flow'))
    return SimpleNamespace(pc=pc,j=j,d=d,q=q,f=f,clock=clock,hashes={k:sha(v) for k,v in assets.items()})

def row(m=A,*,age=WEEK*1000-1000,**patch):
    stamp=T*1000-age
    return dict(dict(contractAddress=m,chainId='CT_501',migrateTime=stamp,createTime=stamp-1000,
        migrateStatus=1,liquidity=30000,protocol=1001,pairAnchorAddress='USDC'),**patch)
def flow(m=A):
    return row(m,age=900000,protocols=[1001],count5m=100,count5mBuy=65,count5mSell=35,
               volume5m=4000,volume5mBuy=2400,volume5mSell=1600,uniqueTrader5m=65,percentChange5m=4)
def labels(n,p='p'):return [p+str(i) for i in range(n)]
class Client:pass

class Fixture:
    def __init__(self,e,*,anchors=None,launch=(),trend=(),social=(),cooldown=0):
        e.clock.reset()
        self.e=e
        self.clock=e.clock
        self.client=Client()
        self.panels=[list(launch),list(trend),list(social),list(anchors) if anchors is not None else [row()]]
        self.reads=[]
        async def panel(client,i):
            assert client is self.client
            self.reads.append(i)
            return self.panels[i],'',cooldown
        e.pc._panel=panel
        self.a=a=e.f.MarketFeeds.__new__(e.f.MarketFeeds)
        a.client=self.client
        a.launches=e.q.LaunchQueue()
        a.scan_epoch=None
        a._quiet_leads={}
        a._watched={}
        a._watch_poll=None
        a.reviewed={}
        a._resting_reviews={}
        a.direct_enabled=True
        a.funded_search=True
        a.search_sol_price=60
        a._fetch=a._jupiter_ids=None
    async def ctx(self):return await self.e.pc.market_context(self.client)
    async def scan(self,*,profiles=(),gecko=(),held=(),launch=(),jup=(),ray=(),overflow=(),fetched=(A,),
                   rowchanges=None,after=0,before=0,delay_other='',other_seconds=0,enabled=True):
        e=self.e
        clock=self.clock
        a=self.a
        a.funded_search=enabled
        quotes=[]
        times=Counter()
        async def disc(kind):
            times[kind]+=1
            return (list(profiles) if kind=='profiles' else []),'synthetic'
        async def geo(kind):
            times[kind]+=1
            return (dict.fromkeys(launch,clock.now-700) if kind=='new_pools' else list(gecko)),'synthetic'
        async def direct(*args):
            times['direct']+=1
            return e.d.Listing(tuple((m,'pair-'+m) for m in ray),clock.now,clock.tick+300,
                               extra=tuple((m,'pair-'+m) for m in overflow))
        async def top(fetch,on):
            times['jupiter']+=1
            if before:
                await asyncio.sleep(0)
                clock.move(before)
            return e.j.Listing(tuple(jup) if on else (),clock.now,clock.tick+300)
        async def quote(ids):
            assert 0<len(ids)<=30
            quotes.append(list(ids))
            if delay_other and delay_other in ids:
                await asyncio.sleep(0)
                clock.move(other_seconds)
            if after and A in ids:clock.move(after)
            result={}
            for m in ids:
                if m not in fetched:continue
                rec=dict(mint=m,price=1.1,symbol='S',observed_at=clock.now,pair='pair-'+m,
                         dex_id='pumpswap',quote_mint='USDC',age_minutes=11000,liquidity_usd=30000,
                         volume_5m=4100,volume_1h=8000,change_5m=5,buys_5m=64,sells_5m=36)
                if m==A and rowchanges:rec.update(rowchanges)
                result[m]=e.f.Candidate(**rec)
            return result,'synthetic'
        a._discover,a._gecko,a._quotes=disc,geo,quote
        a._direct=SimpleNamespace(discover=direct)
        a._popular=SimpleNamespace(discover=top)
        result,status=await a._market(list(held))
        assert times==dict.fromkeys(('profiles','boosts','new_pools','trending_pools','direct','jupiter'),1)
        flattened=sum(quotes,[])
        return dict(groups=quotes,duplicate_count=len(flattened)-len(set(flattened)),accepted=sorted(result),
                    watched=sorted(a._watched),warm=sorted(m for m,w in a._watched.items() if w.warming_only),
                    panel_reads=self.reads.copy(),resting=sorted(a._resting_reviews),context=list(a.context.leads))

async def scenarios(e):
    out={}
    async def trial(name,*,age=WEEK*1000-1000,anchors=None,t=2,mono=None,panel=None,quiet=(),prior=None,**args):
        if anchors is None:anchors=[row(age=age)]
        z=Fixture(e,anchors=anchors,**(panel or {}))
        first=await z.ctx()
        if prior is not None:
            await z.scan(**prior)
        z.clock.move(t,mono)
        z.a._quiet_leads=dict.fromkeys(quiet,z.clock.now-1)
        r=await z.scan(**args)
        r['initial']=list(first.leads)
        out[name]=r
        return z
    for elapsed in (0,1,2,179,180,181,359,360):
        await trial('elapsed_'+str(elapsed),t=elapsed)
    await trial('min_inclusive',age=600000)
    await trial('too_young_remains_absent',age=599999)
    await trial('too_young_refresh',age=599999,t=360)
    await trial('before_dex',t=0,before=2)
    await trial('after_dex',t=0,after=2)
    await trial('other_result_delayed',t=0,jup=('b',),delay_other='b',other_seconds=2)
    await trial('cache_ttl_cross_after_dex',t=359,age=900000,after=2)
    await trial('normal_cache_ttl_cross_after_dex',t=179,age=900000,after=2)
    await trial('backward_before_minimum',age=600000,t=-.001,mono=2)
    await trial('reverse_wall_at_maximum',t=-.001,mono=2)
    await trial('reverse_monotonic',t=.5,mono=-1)
    await trial('reverse_both',t=-.001,mono=-1)
    await trial('disabled',enabled=False)
    await trial('held',held=(A,))
    await trial('duplicate_direct',anchors=[row(),row(age=900000)])
    await trial('age_ambiguous',anchors=[row(migrateTime=True)])
    await trial('mix',anchors=[row(),row('b',age=900000),row('c',age=599999)],fetched=(A,'b','c'))
    await trial('anchor_order',anchors=[row(),*[row(k,age=900000) for k in 'bcde']],fetched=tuple('abcde'))
    await trial('backoff',panel=dict(cooldown=1000),t=181)
    for name,kw in {
        'profile':dict(profiles=(A,)),
        'trending_gecko':dict(gecko=(A,)),
        'launch_queue':dict(launch=(A,)),
        'base_launch':dict(panel={'launch':[row(age=1200000)]}),
        'base_trend':dict(panel={'trend':[row(age=1200000)]}),
        'base_social':dict(panel={'social':[dict(metaInfo=row(age=1200000))]}),
        'jupiter':dict(profiles=['p'],jup=(A,)),
        'raydium':dict(profiles=['p'],ray=(A,),rowchanges={'dex_id':'raydium'}),
        'raydium_extra':dict(profiles=['p'],overflow=(A,),rowchanges={'dex_id':'raydium'}),
        'other_pool':dict(profiles=['p'],ray=(A,),rowchanges={'dex_id':'raydium','pair':'other'}),
        'noncanonical':dict(profiles=['p'],jup=(A,),rowchanges={'pair':'other'}),
        'quiet':dict(profiles=['p'],jup=(A,),rowchanges={'volume_5m':700}),
        'jup_31':dict(profiles=['p'],jup=labels(30,'j')+[A]),
        'jup_30':dict(profiles=['p'],jup=labels(29,'j')+[A]),
        'ray_jup':dict(profiles=['p'],ray=(A,),jup=(A,)),
        'flow_31':dict(profiles=['p'],panel={'trend':[flow(m) for m in labels(60,'f')+[A]]}),
        'flow_30':dict(profiles=['p'],panel={'trend':[flow(m) for m in labels(59,'f')+[A]]}),
        'flow_only':dict(profiles=['p'],panel={'trend':[flow(m) for m in labels(30,'f')+[A]]}),
        'flow_quiet':dict(profiles=['p'],panel={'trend':[flow(m) for m in labels(30,'f')+[A]]},rowchanges={'volume_5m':700}),
    }.items():
        await trial('pre_'+name,**kw)
        await trial('cross_'+name,t=0,after=2,**kw)
    thirty=labels(30,'h')
    pressure={'launch':[row(k,age=1200000) for k in thirty]}
    await trial('full_original',panel=pressure,fetched=(A,thirty[-1]))
    await trial('full_idle',panel=pressure,quiet=[thirty[-1]],fetched=(A,thirty[-1]))
    await trial('idle_cross',panel=pressure,quiet=[thirty[-1]],fetched=(A,thirty[-1]),t=0,after=2)
    await trial('expiry_30_plus_multiple',profiles=labels(29),jup=(A,))
    await trial('preexisting_watch_due',profiles=['p'],prior={},t=32)
    await trial('preexisting_watch_early',profiles=['p'],prior={},t=5)
    await trial('preexisting_watch_cross',profiles=['p'],prior={},age=WEEK*1000-31000,t=30,after=2)
    await trial('preexisting_watch_changed',profiles=['p'],prior={},t=32,rowchanges={'pair':'other'})
    z=Fixture(e)
    await z.ctx()
    z.clock.move(2)
    x=await z.ctx()
    z.clock.move(-1.5,1)
    y=await z.ctx()
    out['clock_reentry']={'expired':list(x.leads),'reentry':list(y.leads)}
    z=Fixture(e)
    await asyncio.gather(*(z.ctx() for _ in range(6)))
    z.clock.move(181)
    await asyncio.gather(*(z.ctx() for _ in range(6)))
    out['coalesced']={'reads':z.reads}
    z=Fixture(e)
    pc=e.pc
    legacy=pc.PublicContext((A,'b'),'synthetic',{},250,('b',))
    pc._cache[z.client]=pc._Cache(until=250,context=legacy,standard=pc.PublicContext(('b',)),usdc_until=361,usdc_ids=(A,))
    out['legacy_raw']=await z.scan(fetched=(A,'b'))
    z.clock.move(181)
    out['legacy_rebuilt']=await z.scan(fetched=(A,'b'))
    z=Fixture(e)
    pc._cache[z.client]=pc._Cache(until=250,context=pc.PublicContext((A,),'synthetic',{},250),usdc_until=361)
    out['legacy_context']=await z.scan()
    return out

async def sweep(e):
    calls=Counter()
    for offset in range(1000):
        for side in ('min','max'):
            age=(600 if side=='min' else WEEK)*1000-offset
            stamp=(T*1000+offset)/1000
            bad=math.nextafter(stamp, -math.inf if side=='min' else math.inf)
            hint=[row(age=age)]
            assert e.pc._usdc_leads(hint,stamp)==(A,)
            assert e.pc._usdc_leads(hint,bad)==()
            calls[side+'_inclusive']+=1
            calls[side+'_outside']+=1
            if side=='max':
                z=Fixture(e,anchors=hint)
                await z.ctx()
                z.clock.now=stamp
                calls['cached_at_exact_max']+=int(A in (await z.ctx()).leads)
                z.clock.now=bad
                calls['cached_beyond_max']+=int(A in (await z.ctx()).leads)
    return dict(calls)

async def report(root):
    # Windows creates its own local asyncio socketpair at loop startup.
    # Keep all socket actions blocked from here on, before reading any staged code.
    sys.addaudithook(guard)
    e=load(root)
    return dict(source=e.hashes,design=sha((HERE/'Scope.md').read_bytes()),tool=sha(Path(__file__).read_bytes()),
         cases=await scenarios(e),fractional=await sweep(e))

if __name__=='__main__':
    assert len(sys.argv) in (3,4)
    target,name=sys.argv[1:3]
    assert re.fullmatch('[A-Za-z0-9_-]+',name)
    root=BASE if target=='base' else (HERE.parent/target).resolve()
    r=asyncio.run(report(root))
    packed=(json.dumps(r,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/(name+'.json')
    if sys.argv[3:]==['--record']:
        with path.open('xb') as f:f.write(packed)
    assert path.read_bytes()==packed
    print(sha(packed),len(r['cases']),r['fractional'])
