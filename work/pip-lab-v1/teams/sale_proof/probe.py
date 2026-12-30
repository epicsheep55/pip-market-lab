"""PIP-92. Extract only the sealed declarations. All clocks and records are invented."""
from __future__ import annotations
import ast
from collections import defaultdict,OrderedDict
from dataclasses import dataclass,replace
from datetime import UTC,datetime
from decimal import Decimal,InvalidOperation,localcontext
from fractions import Fraction
import hashlib,json,math,re,runpy,sys
from pathlib import Path
from types import SimpleNamespace as NS

HERE=Path(__file__).resolve().parent
PIN='1365f7d4894e117df64f9f8db36dfb32a77869fbabb18524b4156d0a52baa5e3'
assert sys.flags.isolated and sys.flags.no_site and __debug__ and sys.version_info[:2]==(3,12)
def digest(b):return hashlib.sha256(b).hexdigest()
blob=(HERE/'Inputs.json').read_bytes()
assert digest(blob)==PIN
pins=json.loads(blob)
assert digest((HERE/'pin.py').read_bytes())==pins['pin']
setup=runpy.run_path(str(HERE/'pin.py'))
assert setup['pin']()==blob and pins['changed']==['data/feeds']


def block(event,args):
    if event.startswith(('socket.','urllib.','http.','subprocess.','os.system','os.spawn')):
        raise RuntimeError('offline only')


sys.addaudithook(block)
T=1_700_000_000
M,P,Q,D,A=('Z'*31+x for x in 'A2345')
class FixtureIds:
    # Only an identity stand-in for invented fixture strings. No cryptographic tests.
    @staticmethod
    def from_string(s):
        if not isinstance(s,str) or len(s) not in (32,64):raise ValueError
        return s


class Timer:
    def __init__(self):self.t=T
    def time(self):return self.t
    def monotonic(self):return self.t-T+1000


class Timeout:
    def __init__(self,budget):self.budget=budget
    async def __aenter__(self):return self
    async def __aexit__(self,*args):return False


class Event:
    def set(self):pass
    async def wait(self):raise AssertionError('unexpected wait')


def complete(coro):
    try:coro.send(None)
    except StopIteration as done:return done.value
    raise AssertionError('only synchronous synthetic events are allowed')


def extract(tree,selected,env,methods=None):
    names=set(selected.split())
    parts=[]
    for node in tree.body:
        key=''
        if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):key=node.name
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name):key=node.targets[0].id
        if key in names:
            if methods and key in methods:
                node.body=[m for m in node.body if getattr(m,'name','') in methods[key].split()]
            parts.append(node)
            names.remove(key)
    assert not names,names
    exec(compile(ast.Module(parts,[]),'<review>','exec'),env)


def declarations(folder):
    def tree(name):
        src=(setup['LAB']/folder/(name+'.py')).read_bytes()
        assert digest(src)==pins['files'][folder][name]
        return ast.parse(src)
    e=dict(__name__=__name__,dataclass=dataclass,replace=replace,datetime=datetime,UTC=UTC,
           Decimal=Decimal,Fraction=Fraction,InvalidOperation=InvalidOperation,localcontext=localcontext,
           math=math,re=re,defaultdict=defaultdict,OrderedDict=OrderedDict,time=Timer(),
           Signature=FixtureIds,Pubkey=FixtureIds,asyncio=NS(timeout=Timeout,Event=Event))
    for name,selected in [
        ('core/models','MAX_AGE Candidate'),('agents/common','number fresh'),
        ('agents/proof','recent_sale count quote_problem'),
        ('agents/risk','MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues'),
        ('data/entry_quotes','clear_quote'),('data/flow_continuity','PAGE'),
        ('data/volume_windows','WINDOW'),('core/pipeline','trade_samples'),
        ('data/evidence','LARGE_SWAP_USD MAX_SWAPS ADDRESS DECIMAL_AMOUNT _address _positive _same_fill '
                         '_trades _executed _flow_number _tape')]:
        extract(tree(name),selected,e)
    assert (e['MAX_SWAPS'],e['MAX_AGE'],e['WINDOW'])==(300,120,300)
    route=next(n for n in ast.walk(tree('core/pipeline')) if isinstance(n,ast.AsyncFunctionDef) and n.name=='_routes')
    # The synthetic book always refuses after the sale test. The positive
    # branch cannot call a service or import product code.
    extract(ast.Module([route],[]),'_routes',e)
    def choice(n):
        return isinstance(n,ast.If) and 'shrine_fallback' in ast.unparse(n) and n.lineno==602
    condition=next(n.test for n in ast.walk(tree('data/evidence')) if choice(n))
    e['backup_condition']=compile(ast.Expression(condition),'<fallback condition>','eval')
    win={}
    extract(tree('data/gecko_window'),'LIMITED COOLING',win)
    e['gecko_window']=NS(LIMITED=win['LIMITED'],COOLING=win['COOLING'])
    s={**e,'_feeds':{},'_enabled':lambda:True,'WSOL':Q}
    extract(tree('data/shrine'),'SOL PRICE TRADES MAX_POOLS MAX_ROWS IDLE_SECONDS _number _address _eligible '
            '_units _usd _trade _Pool _Feed watch_pools _start warm_fallback fallback has_recent_sample',s,
            {'_Feed':'__init__ reset notify retire stage event rows active summary'})
    # The functional fallback subset has no HTTP or socket class.
    assert not hasattr(s['_Feed'],'run')
    return NS(**e),NS(**s)


def token(e):
    return e.Candidate(mint=M,pair=P,quote_mint=Q,creator=D,symbol='TEST',price=1,observed_at=T,
                       dex_id='pumpswap',contract_safe=True,mint_disabled=True,freeze_disabled=True,
                       largest_pct=6,top10_pct=25,lp_locked_pct=100,liquidity_usd=50000,
                       age_minutes=30,audit_at=T)


def stamp(t):return datetime.fromtimestamp(t,UTC).isoformat()
def actor(i):return 'B'*27+str(i+11111).replace('0','9')
def tx(i):return 'D'*58+str(100000+i)
def trade(i,buy=True,*,when=T,wallet=None,signature=None,**edits):
    t=dict(tx_hash=signature or tx(i),tx_from_address=wallet or actor(i),block_timestamp=stamp(when),
           from_token_address=Q if buy else M,to_token_address=M if buy else Q,from_token_amount=1,
           to_token_amount=1,kind='buy' if buy else 'sell',pool_address=P,is_anomalous=False,
           volume_in_usd='1')
    t.update(edits)
    return dict(id=str(i),type='trade',attributes=t)


def observed(e,rows,*,creator=D,alias='',source='GeckoTerminal'):
    values,detail=e._tape(rows,M,creator,set(),e.time.time(),pool=P,quote=Q,source=source,
                          alias=alias,alias_sales={} if alias else None)
    c=replace(token(e),creator=creator,**values)
    return c,dict(flow=c.flow_at is not None,sellers=c.seller_wallets,
                  recent=e.recent_sale(c,e.time.time()),detail=detail)


def cases(e):
    buys=[trade(i) for i in range(1,6)]
    sell=trade(7,False)
    valid=[*buys[:4],sell]
    out={}
    def add(name,rows,n,**kw):
        c,r=observed(e,rows,**kw)
        assert (r['sellers'],r['recent'])==(n,n==1),name
        out[name]=r
        return c
    live=add('five_distinct_transactions',valid,1)
    add('four_distinct_transactions',valid[1:],None)
    add('only_buys',buys,0)
    add('creator_unknown',valid,0,creator='')
    add('creator_sale',buys+[trade(7,False,wallet=D)],0)
    add('fee_alias_sale',buys+[trade(7,False,wallet=A)],0,alias=A)
    add('same_transaction_buy',buys+[trade(7,False,wallet=actor(1),signature=tx(1))],0)
    add('new_buy_old_sale',buys+[trade(7,False,when=T-121)],0)
    add('future_sale',buys+[trade(7,False,when=T+1)],0)
    add('disputed_signature',buys+[trade(7,False,signature=tx(2))],None)
    add('different_pool',buys+[trade(7,False,pool_address=A)],0)
    add('bad_leg',buys+[trade(7,False,from_token_amount=0)],0)
    add('missing_usd',buys+[trade(7,False,volume_in_usd=None)],None)
    add('duplicated_fill',valid+[sell],1)
    add('empty',[],None)
    add('old_only',[trade(i,i!=7,when=T-121) for i in range(1,8)],None)
    add('too_many',[trade(i,i!=4) for i in range(301)],None)
    edge=add('edge',buys+[trade(7,False,when=T-120)],1)
    assert e.recent_sale(edge,T) and not e.recent_sale(edge,T+.001)
    for change in [dict(mint=''),dict(pair=''),dict(creator=''),dict(seller_wallets=True),
                   dict(seller_wallets=0),dict(seller_wallets=10**9+1),dict(sale_at=T+1),
                   dict(flow_at=T-1),dict(flow_at=T+1),dict(sale_at=T-120.001)]:
        assert not e.recent_sale(replace(live,**change),T)
    def route(c):
        return complete(e._routes(NS(mode='live'),object(),c,dict(stale=True),defer=True))
    guard='Quote skipped after a failed safety check'
    reason='Quote skipped · no verified recent independent sale'
    after='Quote skipped · account is unavailable or full'
    gates=[]
    for c,expected in [(token(e),reason),(replace(token(e),creator=''),reason),
                       (replace(token(e),migration_verified=False),guard),
                       (replace(token(e),audit_at=None),guard),(live,after)]:
        r=route(c)
        assert r.quote_status==expected and e.quote_problem(r,None,T)==expected and not r.quote_full
        gates.append(expected)
    return out,gates,live


def provider(e,live):
    results={}
    for status in ('HTTP 429','HTTP 429 cooldown','local request limit','HTTP 503','unavailable','timeout',
                   'malformed tape','oversized tape','HTTP 403','ok'):
        for timed_out,rows in [(False,[]),(False,[1]),(True,[])]:
            ok=eval(e.backup_condition,vars(e),dict(status=status,rows=rows,timed_out=timed_out,exact_pool=P))
            expected=not timed_out and not rows and status in ('HTTP 429','HTTP 429 cooldown',
                     'local request limit','HTTP 503','unavailable','timeout')
            assert bool(ok)==expected
            if not rows and not timed_out:results[status]=ok
    # Three different primary limitations and two different causal mechanisms
    # can yield the same saved summary string.
    groups={}
    for primary in ('HTTP 429','HTTP 429 cooldown','local request limit'):
        sets=[]
        for evidence in (replace(live,seller_wallets=0,sale_at=None),replace(live,creator='')):
            sample=replace(evidence,notes=(f'GeckoTerminal: {primary} / Shrine: no fresh swaps',))
            sets.append(e.trade_samples([sample],[{'at':T}]))
        assert len(set(sets))==1
        groups[primary]=sets[0]
    assert len(set(groups.values()))==1
    assert e.trade_samples([live],[{'at':T+120.01}]).startswith('0/1 ')
    return dict(fallback_when_empty=results,summary_collision=groups)


def replay(e,s,n,age,late_buy,*,tail=False):
    # Existing in-memory feed, same task throughout. The synthetic clock permits
    # idle extensions at 60-second intervals without creating any new reader.
    c=token(e)
    client=object()
    clock=e.time
    clock.t=T-age
    first=replace(c,observed_at=clock.t)
    s.watch_pools(client,[first])
    f=s._feeds[client]
    f.pools[P]=s._Pool(M)
    f.approved={(s.SOL,''),(s.PRICE,P),(s.TRADES,P)}
    f.status='streaming'
    f.task=NS(done=lambda:False)
    task=f.task
    epoch=f.epochs[P]
    def emit(i,buy):
        at=int(clock.t)
        f.event('sol_price',{'time':at,'priceUSD':100})
        f.event('token_update',{'time':at,'pool':P,'quote':Q,'mint':M,'price':1})
        f.event('trade',dict(pool=P,mint=M,protocol='PUMPSWAP',quote=Q,timestamp=at,signature=tx(i),
                              wallet=actor(i),quote_amount=1,token_amount=1,is_buy=buy))
    s.warm_fallback(client,first)
    for i in range(1,n+1):emit(i,i!=1)
    while clock.t+60<T:
        clock.t+=60
        assert f.active()
        s.warm_fallback(client,replace(c,observed_at=clock.t))
    clock.t=T
    assert f.active() and s._start(client,replace(c,quote_mint=A)) is None
    assert s._start(client,replace(c,dex_id='raydium')) is None
    if tail:emit(n+1,True)
    hint=s.has_recent_sample(client,c)
    summary=f.summary()
    class NewBatch:
        waits=0
        async def wait(self):
            self.waits+=1
            assert self.waits==1
            clock.t=T+.75
            emit(13,late_buy)
    batch=f.changed=NewBatch()
    before=complete(s.fallback(client,c,2.7))
    _,early=observed(e,before,source='Shrine')
    returned=clock.t-T
    if not batch.waits:complete(batch.wait())
    _,later=observed(e,f.rows(c),source='Shrine')
    assert f.task is task and f.epochs[P] is epoch
    del s._feeds[client]
    clock.t=T
    return dict(initial_matched=summary,initial_hint=hint,returned_after=returned,
                rows_at_return=len(before),returned=early,same_feed_at_750ms=later)


def run(folder):
    e,s=declarations(folder)
    values,gates,live=cases(e)
    primary=provider(e,live)
    fallback={}
    for name,n,age,buy,tail in [('ten_old_then_sell',10,121,False,False),('nine_old_then_sell',9,121,False,False),
                               ('ten_old_then_buy',10,121,True,False),('inclusive_edge',10,120,False,False),
                               ('one_fresh_buy',10,121,False,True),('fresh_broad',10,1,True,False)]:
        fallback[name]=replay(e,s,n,age,buy,tail=tail)
    a,b=fallback['ten_old_then_sell'],fallback['nine_old_then_sell']
    assert a['returned_after']==0 and not a['returned']['flow'] and not a['initial_hint']
    assert a['same_feed_at_750ms']['recent']
    assert b['returned_after']==.75 and b['returned']['recent']
    assert fallback['ten_old_then_buy']['same_feed_at_750ms']['flow']
    assert not fallback['ten_old_then_buy']['same_feed_at_750ms']['recent']
    assert fallback['inclusive_edge']['returned']['recent']
    assert fallback['fresh_broad']['initial_hint'] and fallback['fresh_broad']['returned']['recent']
    assert fallback['one_fresh_buy']['returned']['flow'] and not fallback['one_fresh_buy']['returned']['recent']
    return dict(tape=values,precedence=gates,primary=primary,backup=fallback)


if __name__=='__main__':
    a,b=map(run,setup['SOURCES'])
    assert a==b
    output=setup['canon'](dict(inputs=PIN,probe=digest(Path(__file__).read_bytes()),equal_copies=True,
                         scope='offline synthetic trade rows and simulated clock only',result=a))
    path=HERE/'Evidence.json'
    if sys.argv[1:]==['--record']:
        with path.open('xb') as f:f.write(output)
    else:assert len(sys.argv)==1
    assert path.read_bytes()==output
    print('PASS',digest(output),len(a['tape']),'tape cases',len(a['backup']),'fallback sequences')
