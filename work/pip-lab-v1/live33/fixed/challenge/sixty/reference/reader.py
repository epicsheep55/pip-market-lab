"""Offline AST slices with synthetic callbacks. No imports from the study or app."""
import ast
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as NS
import json
import math
import re

FIXED = Path(__file__).resolve().parents[3]
READER = '60ab48a57bcfef66a9cc5b13093f19a36caaff8b5af3998082364a6d8bd0c1ae'
ADAPTER = '55d61625b77771b67eb309311207d3ec64a98672645d647ef07590885e01b69e'
GUARD = '43db6617f443854de6108d1de50b77d0ec4b9f87bca404696773c154895f9435'
ROUTE = '8b141236ab377837b889ec6fa33dc4e2fa0769598ba6f10b3bef63ec1fd1b83d'


def source(name, digest):
    raw = (FIXED/name).read_bytes()
    assert sha256(raw).hexdigest() == digest, name
    return ast.parse(raw)


def lift(tree, names, constants, methods=(), **env):
    ns = dict(Fraction=Fraction, Decimal=Decimal, math=math, re=re, json=json,
              SimpleNamespace=NS, deepcopy=deepcopy, **env)
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0],'id',None) in constants:
            nodes.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names:
            if node.name == 'Attempt':
                node.body = [fn for fn in node.body if fn.name in methods]
            nodes.append(node)
    exec(compile(ast.Module(nodes, []), '<inert checks>', 'exec'), ns)
    return ns


def fixture(reader, timing, guard):
    calls = []
    def plan(c, profile):
        calm = -2 <= c.btc_change_pct <= 100 and -3 <= c.sol_change_pct <= 100 and 0 <= c.volatility_pct <= 12
        bps = 750 if calm and c.liquidity_usd >= 50000 else 500
        if calm and c.liquidity_usd >= 100000 and c.whale_wallets >= 3:
            bps = 1000
        return NS(amount=profile['equity']*bps/10000, gas_usd=.02 if calm else .03)
    def select(book, token, amount, **hooks):
        calls.append((book is ns['REFERENCE'], amount, hooks['cycle'], hooks['proof'] is proof))
        hooks['on_selected'](object())
        return dict(usdc=1., reference_guard=lambda c,r:c is token and r==1.)
    def order(c, a, b, n):
        return dict(amount=str(n), slippageBps='74')
    preview=NS(eligible=lambda *_:True, priced=lambda *_:True, placeholder=lambda:'local',
               params=lambda p,a,b,n:dict(amount=str(n), slippageBps='75',dynamicSwap='false'))
    now = 105000000, 15000000000
    stamp = 105000000000, now[1]
    ns = lift(deepcopy(reader),
        {'need','obj','amount','features','sized','disarmed','elapsed','safe_age','is_valid','Attempt'},
        {'METHODS','REFERENCE','EIGHT','MODELS','JUP'},
        {'__init__','guard','valid','safe','prepare','safe_at_check','test'},
        make_plan=plan, disconnected=lambda *_:True, clocks=lambda:now, wall=lambda:(105.,now[1]),
        exact_clock=lambda:stamp, time=NS(time=lambda:105.), market=lambda *_:True, warning=lambda *_:False,
        chart_blocks_entry=lambda *_:False, deferred_quotes=lambda *_:False, reference_options=select,
        reference_usdc=lambda *_a,**_kw:1., preview=preview, USDC='unit', WSOL='wrapped', guard=guard, timing=timing,
        route=NS(_order_params=order,_preflight=lambda *_:None),
        capture_deadline=lambda *_a,**_kw:NS(wall=Fraction(102),tick=12000000000,budget=Fraction(27)))
    def clock(t):
        return NS(wall=t, tick_ns=(t-90)*10**9, age=0, date_age=0)
    token=NS(mint='coin',pair='pool',creator='issuer',quote_mint='unit',liquidity_usd=50000,
             btc_change_pct=-2, sol_change_pct=-3, volatility_pct=12, whale_wallets=0,
             migration_source='Solana finalized · PumpSwap', observed_at=100,
             migration_at=102, audit_at=102, macro_at=102, flow_at=103, sale_at=103)
    proof=NS(cycle=1, mint_clock=clock(101), price_clock=clock(102))
    client=NS(auth=None, follow_redirects=False, params={}, cookies={})
    fence=NS(base=(100000000,10000000000), stage=(104000000,14000000000),
             open=ns['disarmed'], position=1, phase='pricing', suspended=set())
    def build(candidate=token):
        item=ns['Attempt'](client,fence,1,candidate,plan(candidate,ns['EIGHT']),proof,(103000000,13000000000))
        fence.active=item
        return item
    return ns, build, token, calls, now


def lots(reader):
    # Inspect the amount and reported slippage validation block without a request method.
    attempt=next(n for n in reader.body if isinstance(n,ast.ClassDef) and n.name=='Attempt')
    parts=next(n.body for n in attempt.body if n.name=='receive')
    checks=[n for n in parts if 661 <= n.lineno <= 666]
    assert len(checks)==5
    receipt=compile(ast.Module(checks,[]),'<local receipt>', 'exec')
    ns=lift(reader,{'fields','need','valid_units'},{'JUP','DEX','GECKO','KRAKEN','RUG','RPC'},
            controlled=lambda q:(ns['JUP'],'order',q.params),USDC='unit',
            checks=NS(QUOTE='order',Unavailable=ValueError))
    def params(c,src,dst,n):
        return dict(amount=str(n), slippageBps='74', inputMint=src, outputMint=dst)
    ns['route']=NS(_order_params=params)
    rejects=0
    for kind,quantity in [('entry',600000),('sale',992600)]:
        a=NS(issued=int(kind=='sale'),c=NS(mint='token'),raw=600000,entry_min=992600,
             bps=74,method='Order',next=quantity,lot={})
        scope=NS(phase='pricing',active=a)
        src,dst=('unit','token') if kind=='entry' else ('token','unit')
        req=NS(url=NS(copy_with=lambda **kw:'order'),content=b'')
        for n in (quantity,quantity-1,quantity+1):
            a.next=n
            req.params=params(a.c,src,dst,n)
            a.expect=(kind,'order',req.params)
            try:
                assert ns['fields'](req,scope)==kind and n==quantity
            except ValueError:
                assert n!=quantity
                rejects+=1
        a.next=quantity
        good=dict(inputMint=src,outputMint=dst,inAmount=str(quantity),outAmount='1000000',
                  otherAmountThreshold='992600',slippageBps=74)
        for delta in ({},dict(inAmount=str(quantity+1)),dict(inAmount=str(quantity-1)),
                      dict(inAmount=quantity),dict(inAmount=str(float(quantity))),
                      dict(slippageBps=74.),dict(slippageBps=75),dict(slippageBps=73)):
            ns.update(self=a,kind=kind,src=src,dst=dst,data=good|delta)
            try:
                exec(receipt,ns)
                assert not delta
            except ValueError:
                assert delta
                rejects+=1
    assert rejects==18
    return rejects


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    reader=source('operator/sixty/reader.py', READER)
    source('routing/sixty/dispatcher.py', ROUTE)
    g=source('validation/eight/guard.py', GUARD)
    a=source('validation/sixty/adapter.py', ADAPTER)
    def inert(tree, constants):
        names={n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
        env=lift(tree,names,constants)
        return NS(**{n:env[n] for n in names})
    timing=inert(a, {'N','GAP','EVENTS'})
    guard=inert(g, {'NS','STEPS'})
    ns, build, token, calls, now=fixture(reader,timing,guard)
    previous=(102000000,12000000000)
    assert ns['disarmed']() and ns['METHODS']==['Order']*12
    primary=build()
    assert primary.prepare() and primary.safe() and primary.test('entry',now,previous)==now
    assert calls == [(True,.6,1,True)] and primary.raw==primary.next==600000
    assert ns['sized'](token)['target_10']==750000
    count=0
    for name in ('REFERENCE','EIGHT'):
        profile=ns[name]
        for k,value in list(profile.items()):
            if type(value) is bool: change=not value
            elif type(value) in (int,float): change=value+1
            elif type(value) is str: change='changed'
            else: change=[1]
            profile[k]=change
            assert not ns['disarmed']() and not primary.safe()
            profile[k]=value
            count+=1
        profile['entry_strategy']='changed'
        assert not ns['disarmed']()
        del profile['entry_strategy']
        count+=1
    assert ns['disarmed']()
    for difference in (dict(liquidity_usd=49999),dict(liquidity_usd=100000,whale_wallets=3),
                       dict(btc_change_pct=-2.01),dict(sol_change_pct=-3.01),dict(volatility_pct=12.01)):
        candidate=NS(**(vars(token)|difference))
        assert not build(candidate).prepare()
    assert len(calls)==1
    for name, value in (('raw',599999),('raw',600001),('position',2),('slot',2),
                        ('plan',NS(amount=.75,gas_usd=.02))):
        item=build()
        assert item.prepare()
        setattr(item,name,value)
        assert not item.safe()
    for name,value in [('liquidity_usd',50001),('mint','other'),('pair','second')]:
        candidate=deepcopy(token)
        item=build(candidate)
        assert item.prepare()
        setattr(candidate,name,value)
        assert not item.safe()
    for field in ('c','proof'):
        item=build()
        assert item.prepare()
        setattr(item,field,deepcopy(getattr(item,field)))
        assert item.valid(now) and item.test('entry',now,previous) is None and not item.wire.ready
    # Synthetic local-state alteration only. No normal token reader produces these fields.
    aliases=[]
    for field,value in [('raw',600000.), ('slot',True), ('position',True)]:
        item=build()
        assert item.prepare()
        setattr(item,field,value)
        if item.valid(now):
            aliases.append(field)
    assert aliases==['raw','slot','position']
    return dict(reader=READER, mutable_profile_checks=count, native_raw=primary.raw,
                comparison_raw=ns['sized'](token)['target_10'], unsupported_before_selector=5,
                drift_rejected=8, equal_clones_refused_by_wire=2, local_numeric_aliases=aliases,
                wire_quantity_and_bps_denials=lots(reader),synthetic_entry_check=True, external_requests=0)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
