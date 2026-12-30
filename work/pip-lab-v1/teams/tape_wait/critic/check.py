"""PIP-93 synthetic counterexamples. No application or external module imports."""
from __future__ import annotations

import ast,hashlib,json,math,re,runpy,sys
from collections import defaultdict,OrderedDict
from dataclasses import dataclass,field,replace
from datetime import UTC,datetime
from decimal import Decimal,InvalidOperation,localcontext
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace as Box

assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
HERE=Path(__file__).resolve().parent
PIN='028d14d688f910971eb2400b2299fc8e1de866a0e0588f0ae9e9c774b1289bbc'
def sha(b):return hashlib.sha256(b).hexdigest()
data=(HERE/'Inputs.json').read_bytes()
assert sha(data)==PIN
files=json.loads(data)
assert sha((HERE/'pin.py').read_bytes())==files['script']
index=runpy.run_path(str(HERE/'pin.py'))
assert index['inventory']()==files

def airgap(event,args):
    if event.startswith(('socket.','http.','urllib.','subprocess.','os.system','os.spawn')):
        raise RuntimeError('Fixture only')
    if event=='open':
        loc,mode,_=args
        if isinstance(loc,(str,bytes)) and not str(loc).endswith('.py'):
            assert Path(loc).resolve().parent==HERE and Path(loc).name=='Cases.json'

sys.addaudithook(airgap)
T=1740000000
AL='ABCDEFGHJKLMNPQRSTUVWXYZ'
def key(i):
    return 'B'*29 + AL[i//len(AL)**2]+AL[i//len(AL)%len(AL)]+AL[i%len(AL)]
def sig(i):return 'C'*32+key(i)
M,P,Q,I,F=map(key,range(1,6))

class FakeParsing:
    @staticmethod
    def from_string(label):
        if len(label) not in (32,64):raise ValueError
        return label

class Clock:
    t=T
    def time(self):return self.t
    def monotonic(self):return 1000+self.t-T

class NoFlow:
    def prune(self,now):pass
    def discard(self,pool):pass

class Signal:
    def set(self):pass
    def clear(self):pass
    async def wait(self):raise AssertionError('no real waits')

class Tasks:
    # Model only the completed primary and local tasks used by enrich.
    Event=Signal
    def __init__(self,clock,elapsed,local):
        self.clock,self.elapsed,self.local=clock,elapsed,local
        self.spans=[]
    def timeout(self,seconds):
        self.spans.append(seconds)
        return self
    async def __aenter__(self):return self
    async def __aexit__(self,*args):return False
    def to_thread(self,fn):return self.local
    def create_task(self,doc):return Box(done=lambda:True,local=doc)
    async def gather(self,local,tape):
        self.clock.t+=self.elapsed
        return local.local,([], 'HTTP 429 cooldown')


def finish(coro):
    try:coro.send(None)
    except StopIteration as r:return r.value
    raise AssertionError('a real await escaped the fixture')


def declarations(name,target,keys,keep=None):
    data=(index['base']/(name+'.py')).read_bytes()
    assert sha(data)==files['modules'][name]
    wanted=set(keys.split())
    nodes=[]
    for n in ast.parse(data).body:
        k=getattr(n,'name',None)
        if isinstance(n,ast.Assign):k=getattr(n.targets[0],'id',None)
        if k not in wanted:continue
        wanted.remove(k)
        if keep and k in keep:
            n.body=[m for m in n.body if getattr(m,'name',None) in keep[k].split()]
        nodes.append(n)
    assert not wanted,wanted
    exec(compile(ast.Module(nodes,[]),name,'exec'),target)


def modules():
    env=dict(__name__=__name__,time=Clock(),math=math,re=re,dataclass=dataclass,field=field,
             replace=replace,Fraction=Fraction,Decimal=Decimal,InvalidOperation=InvalidOperation,
             localcontext=localcontext,datetime=datetime,UTC=UTC,defaultdict=defaultdict,
             OrderedDict=OrderedDict,WSOL=Q,USDC=key(6),Pubkey=FakeParsing,Signature=FakeParsing)
    declarations('core/models',env,'Candidate MAX_AGE')
    declarations('agents/common',env,'number fresh')
    declarations('agents/proof',env,'recent_sale count')
    declarations('data/volume_windows',env,'WINDOW')
    declarations('data/flow_continuity',env,'PAGE')
    sh=dict(env,_enabled=lambda:True,_feeds={},asyncio=Tasks(env['time'],0,{}))
    declarations('data/shrine',sh,
              'MAX_ROWS IDLE_SECONDS MAX_POOLS SOL PRICE TRADES _number _address _eligible _trade '
              '_units _usd _Pool _Feed _start fallback watch_pools has_recent_sample',
              {'_Feed':'__init__ reset notify stage retire event rows active'})
    assert not hasattr(sh['_Feed'],'run')
    owner=dict(env,_states={},_HTTP_ERRORS=(ValueError,),launch_origin=Box(Origin=Box),
                 _origin_scope=lambda c,r:(c.mint,c.pair,c.quote_mint,r['creator']),
                 _long_allowed=lambda s:True,_SYSTEM_PROGRAM='placeholder')
    declarations('data/creator',owner,'_address _eligible _note CreatorWarnings _cached_origin resolved_creator')
    ev=dict(env,VolumeWindows=dict,FlowHistory=NoFlow,_states={},CreatorWarnings=owner['CreatorWarnings'],
            _read_observations=object(),gecko_window=Box(LIMITED='local request limit'),
            resolved_creator=owner['resolved_creator'],record_volume=lambda *args:{})
    declarations('data/evidence',ev,'_ENRICH_TIMEOUT LARGE_SWAP_USD MAX_SWAPS ADDRESS DECIMAL_AMOUNT '
                 '_State _address _recent _count _social _history _positive _same_fill _trades _executed '
                 '_flow_number _tape _sale_expiry enrich')
    return sh,owner,ev


S,O,E=modules()
clock=S['time']


def entry(tag,wait,*,execution=0.,spent=0.):
    # Every case starts before the first observation on a pre-staged live stream.
    client=object()
    deadline=1000.5 if tag=='signer_expiry' else 1300.
    origin=Box(scope=(M,P,Q,F),signer=I)
    O['_states'][client]=Box(origins={origin.scope:(deadline,origin)})
    base=T+.125 if tag=='repriced' else T
    clock.t=base
    quote_at=T-120 if tag=='pool_age' else T
    c=E['Candidate'](M,'X',1,quote_at,pair=P,quote_mint=Q,creator=F,dex_id='pumpswap',
                     audit_at=T-600 if tag=='audit_age' else T)
    report=dict(creator=F,mint=M)
    state=E['_states'][client]=E['_State']()
    initial_doc={}
    previous=F if tag=='split_alias' else I
    if tag in ('split_alias','split_signer','different_provider'):
        provider='GeckoTerminal' if tag=='different_provider' else 'Shrine'
        state.sales[M,previous,provider]={sig(495):(T-300,Fraction(125))}
    if tag=='prior_provider_warning':
        state.sales[M,I,'GeckoTerminal']={sig(495):(T-300,Fraction(250))}
    if tag=='prior_flag':
        state.flags[M,I,'dev_rugs']=(T-300,1)
    if tag=='local_history':
        initial_doc={'creators':{I:dict(as_of=T-86400,rugs=1)}}
    ops=Tasks(clock,spent,initial_doc)
    S['asyncio']=E['asyncio']=ops
    S['watch_pools'](client,[c])
    f=S['_feeds'][client]
    f.pools[P]=S['_Pool'](M)
    f.approved={(S['PRICE'],P),(S['TRADES'],P),(S['SOL'],'')}
    f.task=Box(done=lambda:False)
    f.status='streaming'
    f.until=clock.monotonic()+75
    epoch=f.epochs[P]
    task=f.task
    def mark(at,price=1):
        f.event('token_update',dict(pool=P,time=at,quote=Q,mint=M,price=price))
    def rate(at):f.event('sol_price',dict(time=at,priceUSD=125))
    def emit(at,num,actor,buy,dollars,*,bad=False):
        units=Decimal(dollars)/125
        f.event('trade',dict(pool=P,timestamp=at,signature=sig(num),wallet=actor,is_buy=buy,
                             mint=M,quote=Q,protocol='PUMPSWAP',quote_amount=units,
                             token_amount=0 if bad else units))
    age={'match_boundary':120,'sale_ages_out':300,'mark_pruned':299,'repriced':120}.get(tag,150)
    when=T-age
    clock.t=when
    mark_time=when-2 if tag=='repriced' else when-1 if tag=='mark_pruned' else when
    mark(mark_time)
    rate(when)
    adverse=tag in ('sale_ages_out','mark_pruned','fifo','dispute','repriced','pool_age','rotation','cooldown','task_change')
    first_value=250 if adverse else 125 if tag.startswith('split_') or tag=='different_provider' else 25
    emit(when,0,previous,False,first_value)
    capacity=300 if tag=='fifo' else 10
    for j in range(1,capacity):emit(when,j,key(100+j),True,10)
    clock.t=base
    before=f.rows(c)
    assert len(before)==capacity
    assert len({r['attributes']['tx_from_address'] for r in before})==capacity
    initial=O['resolved_creator'](client,c,report)
    assert initial==I
    outcomes={}
    async def stream(owner,mkt,remaining):
        # Model the two sample times under test, keeping the existing fallback
        # for stream eligibility and row construction. There is no I/O.
        assert owner is client and mkt is c
        assert 0<=wait<=remaining<=2.7
        assert S['_start'](client,c) is f
        outcomes['wait_limit']=round(remaining,3)
        if wait==0:
            r=await S['fallback'](client,c,remaining)
            assert r==before
            return r
        clock.t+=wait
        now=int(clock.time())
        if tag=='rotation':
            f.stage({})
            f.stage({P:M})
        elif tag=='task_change':f.task=Box(done=lambda:False)
        elif tag=='cooldown':f.resume=clock.monotonic()+12
        if tag=='repriced':mark(T-119,price=2)
        mark(now)
        rate(now)
        if tag=='dispute':emit(now,0,I,True,50)
        who=I if tag in ('signer_expiry','known_signer') else key(580)
        emit(now,510,who,tag=='fresh_buy',25,bad=tag=='malformed')
        valid=(f.epochs.get(P) is epoch and f.task is task and not task.done() and f.active()
               and clock.monotonic()>=f.resume and S['_eligible'](c))
        return f.rows(c) if valid else []

    async def observer(owner,out,rug,*,current_sale,sale_until,warnings):
        # Only record the exact values handed to the creator reviewer.
        # Optional latency case models a warning returned at a fixed delay.
        span=ops.spans[-1]
        outcomes['creator_budget']=round(span,3)
        outcomes['authority_same']=out.creator==initial
        outcomes['audit_live']=O['_eligible'](out)
        outcomes['sale_warning']=current_sale
        if execution:
            if execution>span:raise TimeoutError
            warnings.retain(True,False)
            return replace(out,dev_rugs=1)
        return out

    E['shrine_fallback']=stream
    E['observe_launch']=observer
    pending=Box(take=lambda *_:Box(done=lambda:True))
    out=finish(E['enrich'](client,c,report,P,pending))
    now=f.rows(c)
    outcomes.update(
        all_prior_rows_exact=now[:len(before)]==before,
        same_task_epoch=f.epochs.get(P) is epoch and f.task is task,
        stream_current=clock.monotonic()>=f.resume and S['_eligible'](c),
        matched=len(now),sale=E['recent_sale'](out,clock.time()),flow=out.flow_at is not None,
        issuer_dump=bool(out.dev_dumps),issuer_rug=bool(out.dev_rugs),
        timed_out='timed out' in out.dev_status)
    del E['_states'][client],S['_feeds'][client],O['_states'][client]
    return outcomes


def run():
    cases={}
    for name in ('split_signer','split_alias','prior_provider_warning','prior_flag','local_history',
                 'different_provider','sale_ages_out','mark_pruned','fifo','dispute','repriced',
                 'signer_expiry','known_signer','pool_age','audit_age','rotation','cooldown','task_change',
                 'fresh_buy','fresh_sell','malformed','match_boundary','creator_timeout'):
        opts=dict(execution=2,spent=5) if name=='creator_timeout' else {}
        old=entry(name,0,**opts)
        wait=1.75 if opts else .75
        new=entry(name,wait,**opts)
        cases[name]=dict(immediate=old,later=new,delay=wait)
        if name in ('split_signer','split_alias','prior_provider_warning','prior_flag','local_history'):
            assert new['all_prior_rows_exact'] and new['same_task_epoch'] and new['authority_same']
            assert new['audit_live'] and new['stream_current'] and new['sale']
            assert old['issuer_dump'] or old['issuer_rug']
            assert not (new['issuer_dump'] or new['issuer_rug'])
        if name in ('sale_ages_out','mark_pruned','fifo','dispute','repriced'):
            assert old['issuer_dump'] and not new['issuer_dump'] and not new['all_prior_rows_exact']
        if name in ('rotation','task_change','cooldown','pool_age'):
            assert old['issuer_dump'] and not new['issuer_dump'] and not new['sale']
    assert not cases['different_provider']['immediate']['issuer_dump']
    assert not cases['signer_expiry']['later']['authority_same'] and cases['signer_expiry']['later']['sale']
    assert not cases['known_signer']['later']['sale']
    assert not cases['audit_age']['later']['audit_live']
    assert cases['match_boundary']['immediate']['flow']
    assert cases['fresh_sell']['later']['sale']
    assert cases['fresh_buy']['later']['flow'] and not cases['fresh_buy']['later']['sale']
    assert not cases['malformed']['later']['flow']
    assert cases['creator_timeout']['immediate']['issuer_rug']
    assert cases['creator_timeout']['later']['timed_out'] and not cases['creator_timeout']['later']['issuer_rug']
    return cases


if __name__=='__main__':
    cases=run()
    output=dict(inputs=PIN,checker=sha(Path(__file__).read_bytes()),cases=cases,
        scope='Synthetic immediate versus later observation, not a production patch or live replay')
    data=(json.dumps(output,sort_keys=True,indent=2)+'\n').encode()
    target=HERE/'Cases.json'
    if sys.argv[1:]==['--record']:
        with target.open('xb') as f:f.write(data)
    else:assert len(sys.argv)==1
    assert target.read_bytes()==data
    print('PASS',len(cases),sha(data))
