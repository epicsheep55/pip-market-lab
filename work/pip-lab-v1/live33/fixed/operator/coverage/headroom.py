"""Bounded paired discovery measurement, with no quote, audit or voting endpoints."""
from pathlib import Path
import asyncio,runpy,sys,json
import time
from unittest.mock import patch
from collections import Counter
from hashlib import sha256
ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent
ONE=ROOT/'first'
def h(p):return sha256(p.read_bytes()).hexdigest()
def guard(b):
    if not b:raise ValueError('invalid discovery window')
source=PARENT/'study/release.py'
guard(h(source)=='4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897')
base=runpy.run_path(str(source))
protocol=runpy.run_path(str(ROOT/'allocation.py'))
decide=protocol['decide']
discover=base['discover']
f=discover.f
httpx=base['httpx']
us=base['us']
store=base['store']
class Reads(base['Fence']):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.overlap=False
        self.previous_phase=0
    async def handle_async_request(self,req):
        try:
            guard(req.method=='GET' and self.phase=='discovery' and
                  req.url.host in (base['DEX'],base['GECKO']) and
                  base['fields'](req,self) in ('listing','dex_quotes','gecko_lists') and self.counters.total()<120)
        except Exception:
            self.stop=True
            self.rejects['not_discovery']+=1
            raise httpx.RequestError('discovery envelope denied') from None
        return await super().handle_async_request(req)

class Stream:
    def __init__(self):
        self.old=set()
        self.protected=set()
        self.research=set()
        self.coins={}
        self.pools={}
        self.seen={}
    def row(self,c,at,counts):
        good=discover._identity(c) and counts[c.pair]==1
        active=f._entry_hint(c,at) if good else False
        canonical=bool(good and c.dex_id=='pumpswap' and c.quote_mint in (f.WSOL,f.USDC)
                       and f.canonical_pump_address(c) is True)
        return dict(coin=self.coins.setdefault(c.mint,len(self.coins)+1),
             pool=self.pools.setdefault(c.pair,len(self.pools)+1),canonical=canonical,
             valid=bool(good),tier=f._flow_tier(c,at) if active else 0,
             direct=bool(c.quote_mint==f.USDC),ready=bool(f.entry_signal(c)[0]==f.ENTRY_READY),
             surge=bool(f.measured_surge(c)))
    async def step(self,client,scope,position):
        scope.begin(position)
        start=scope.base
        punch={}
        quotes=discover._Run._quotes
        async def observed_batch(owner,mints):
            guard(1<=len(mints)<=30 and all(base['checks'].mint_address(m) for m in mints))
            scope.batches.add('/tokens/v1/solana/'+','.join(mints))
            return await quotes(owner,mints)
        native=f._shortlist
        def observe_shortlist(pool,limit,cycle,reviewed,**kwargs):
            guard(not punch and limit==3 and cycle==position and kwargs==dict(funded_search=False))
            ranked=native(pool,limit,cycle,reviewed,**kwargs)
            punch.update(snapshot=list(pool),original=list(ranked),time=time.time())
            return ranked
        # Keep the baseline's historic choices private to its own selector.
        with patch.object(discover._Run,'_quotes',observed_batch),patch.object(f,'_shortlist',observe_shortlist):
            original,health=await discover.discover(client,position,self.seen)
        guard(scope.open() and health['state'] in ('partial','selected','empty') and punch)
        guard(type(health.get('invalid')) is int and health['invalid']==0)
        guard(health['ranked']==len(original)<=3 and health['slots']==','.join(str(i+1)for i in range(len(original))))
        key=lambda c:(c.mint,c.pair,c.dex_id,c.quote_mint)
        guard(list(map(key,punch['original']))==list(map(key,original)))
        pool=punch['snapshot']
        guard(len(pool)<=180 and len({c.mint for c in pool})==len(pool))
        counts=Counter(c.pair for c in pool)
        rows=[self.row(c,punch['time'],counts) for c in pool]
        guard(all(r['valid'] for r in rows))
        baseline=[self.coins[c.mint]for c in original]
        chosen,edges=decide(rows,baseline,self.old,self.research,self.protected)
        self.protected.update(r['coin'] for r in rows if r['coin'] in baseline and
                              (r['ready'] or r['surge'] or r['tier']==3))
        self.old.update(baseline)
        self.research.update(chosen)
        finish=base['clocks']()
        guard(base['elapsed'](start,finish)<30_000_000_000 and scope.open())
        return dict(position=position,state=health['state'],health=base['page'](health),
                  start_us=start[0],start_ns=start[1],finish_us=finish[0],finish_ns=finish[1],
                  rows=rows,baseline=baseline,chosen=chosen,edges=edges)

def config():
    return dict(scope='Unfunded public discovery only',positions=12,cadence=30,maximum_seconds=600,
           prior='fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3',
           reader=h(source),universe=h(ROOT/'headroom.py'),chooser=h(ROOT/'allocation.py'),
           registered=h(ROOT/'Hypothesis.md'),sources=base['PINS'],scanner=base['PIN'])

async def window(folder,cfg,backend,synthetic=False):
    scope=Reads(backend,cfg['start_us'],cfg['until_us'],folder,offline=synthetic)
    stream=Stream()
    events=[]
    parent=h(folder/'Research.json')
    ended=None
    async with base['session'](scope) as client:
        for p in range(1,13):
            case=dict(position=p,rows=None)
            if not ended:
                if not synthetic:
                    gap=(cfg['start_us']-us())/1e6 if p==1 else 30-(time.monotonic_ns()-scope.base[1])/1e9
                    if gap>0:await asyncio.sleep(gap+.025)
                else:await asyncio.sleep(.005)
                try:
                    guard(scope.open() and us()+30_000_000<cfg['until_us'])
                    async with asyncio.timeout(29.8):
                        case=await stream.step(client,scope,p)
                except Exception as error:
                    ended=dict(position=p,reason='timeout' if isinstance(error,TimeoutError) else 'incomplete')
            events.append(case)
            if p%4==0:
                parent=store(folder/('Block%d.json'%(p//4)),dict(previous=parent,events=events[-4:]))
                print(p,parent,flush=True)
    data=dict(events=events,halt=ended,end=parent,activity=dict(scope.counters),
              http=dict(scope.states),rejections=dict(scope.rejects),issues=dict(scope.problems))
    guard(not scope.requests and not scope.sends and set(data['activity'])<={'listing','gecko_lists','dex_quotes'})
    print('Complete',store(folder/'Discovery.json',data),flush=True)
    return data

if __name__=='__main__':
    guard(sys.argv[1:]==['measure'] and not ONE.exists() and not (ROOT/'STOP').exists())
    cfg=config()
    tested=json.loads((ROOT/'Preflight.json').read_bytes())
    guard(tested['config']==cfg and tested['pass'] is True)
    ONE.mkdir()
    stamp=us()
    cfg.update(sealed_us=stamp,start_us=stamp+4_000_000,until_us=stamp+604_000_000)
    print('Reserve',store(ONE/'Research.json',cfg),flush=True)
    transport=httpx.AsyncHTTPTransport(retries=0,verify=True,trust_env=False,
       limits=httpx.Limits(max_keepalive_connections=6,max_connections=9,keepalive_expiry=20))
    asyncio.run(window(ONE,cfg,transport))
