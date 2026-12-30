"""Compare the unchanged trial02 guards with diagnostic-only clones on synthetic bodies."""
import ast
from copy import deepcopy
from decimal import Decimal
from email.utils import formatdate
from pathlib import Path
import runpy
import time
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
proposal=runpy.run_path(str(HERE/'detail.py'))
Cause=proposal['Cause']
detail=proposal['detail']
tag=proposal['annotate']
read=proposal['at_catch']
# Exact unmodified line positions on the pin. Add a tag only after each original condition failed.
TAGS={
    ('market_checks',101):'Cause.NONOBJECT',
    ('dispatcher',44):'Cause.PROVIDER',
    ('dispatcher',69):'Cause.MIRROR_LIMIT',
    ('dispatcher',156):'Cause.ORDER_LIMIT',
    ('entry_quotes',114):'Cause.PRECISE_LIMIT',
    ('entry_quotes',130):'Cause.DETOUR_SPLIT',
    ('entry_quotes',140):'Cause.DETOUR_SPLIT',
    ('entry_quotes',143):'Cause.POOL_KEY if pool!=c.pair else Cause.POOL_LABEL',
    ('entry_quotes',146):'Cause.DETOUR_SPLIT',
    ('entry_quotes',157):'Cause.ACCOUNTING',
    ('entry_quotes',158):'Cause.DETOUR_ACCOUNTED',
    ('entry_quotes',205):'Cause.NO_PLAN',
    ('entry_quotes',222):'Cause.DETOUR_SHAPE',
    ('entry_quotes',228):'Cause.DETOUR_HOP',
    ('entry_quotes',259):'Cause.POOL_PORTIONS if portions else Cause.POOL_KEY if pool!=c.pair else Cause.POOL_LABEL',
    ('entry_quotes',280):'Cause.ACCOUNTING',
    ('entry_quotes',284):'Cause.OUTPUT',
    ('entry_quotes',290):'Cause.DETOUR_ACCOUNTED if bridge_issue=="unsupported intermediate asset" else None',
    ('route_preview',79):'Cause.BUILD_LIMIT',
    ('route_preview',86):'Cause.POOL_DECODE',
    ('route_preview',91):'Cause.DIRECT',
    ('route_preview',95):'Cause.DIRECT',
}


def clone(module,name,functions,**dependencies):
    tree=ast.parse(Path(module.__file__).read_bytes())
    subset=[f for f in tree.body if isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef))
            and f.name in functions]
    assert len(subset)==len(functions)
    attached=set()
    for f in subset:
        for node in ast.walk(f):
            if isinstance(node,ast.Raise) and (key:=(name,node.lineno)) in TAGS:
                assert key not in attached
                attached.add(key)
                cause=ast.parse(TAGS[key],mode='eval').body
                node.exc=ast.Call(ast.Name('tag',ast.Load()),[node.exc,cause],[])
    assert attached=={k for k in TAGS if k[0]==name}
    ns=dict(vars(module),Cause=Cause,tag=tag,**dependencies)
    # Keep the original module and every predicate untouched.
    content=ast.Module(body=[ast.ImportFrom('__future__',[ast.alias('annotations')],0),*subset],type_ignores=[])
    exec(compile(ast.fix_missing_locations(content),'<synthetic branch test>','exec'),ns)
    return {name:ns[name] for name in functions}


class NoTransport:
    params=()
    auth=None
    headers={}
    def build_request(self,*args,**kwargs):
        return SimpleNamespace(headers={})


class LocalDocument(NoTransport):
    status_code=200
    headers={'age':'0','content-length':'2'}
    def __init__(self,module):
        from collections import Counter
        self.rejects=Counter()
        self.reader=module['StrictStream'](module['httpx'].ByteStream(b'[]'),196608,self)
    def stream(self,*args,**kwargs):
        self.headers=dict(self.headers,date=formatdate(usegmt=True))
        return self
    async def __aenter__(self):
        return self
    async def __aexit__(self,*args):
        return None
    async def aiter_bytes(self,n):
        async for block in self.reader:
            yield block


def observe_exception(route,leg,seen,public_point):
    """Copy dispatch's actual except body in memory. Observe its enum and leg only."""
    tree=ast.parse(Path(route.__file__).read_bytes())
    fn,=[t for t in tree.body if getattr(t,'name',None)=='dispatch']
    original,=[t for t in ast.walk(fn) if isinstance(t,ast.ExceptHandler) and t.name=='exc']
    assert ast.unparse(original.type)=='(route_preview.ImpactLimit, Unavailable)'
    original.body.insert(0,ast.parse("seen.append((leg,read(exc)))").body[0])
    body=ast.Module(body=[fn],type_ignores=[])
    preview=SimpleNamespace(**(vars(route.route_preview)|dict(placeholder=lambda:public_point)))
    ns=dict(vars(route),_leg=leg,seen=seen,read=read,route_preview=preview)
    exec(compile(ast.fix_missing_locations(body),'<synthetic observer>','exec'),ns)
    return ns['dispatch']


async def check(module,inventory):
    from data import entry_quotes as entry
    from tests.test_direct_usdc_preview import direct_build
    from tests.test_migration import POOL
    from tests.test_routes import OWNER
    from dataclasses import replace
    route=module['route']
    preview=module['preview']
    checks=module['checks']
    asset=module['USDC']
    assert {k for k in TAGS}=={(r['source'],r['line']) for r in inventory['retained_candidates']
        if r['scope'] in ('order_only','build_only','either')}
    stamped=clone(entry,'entry_quotes',{'_route','_reject_split_detour','_impact'})
    enriched=clone(preview,'route_preview',{'measure'})
    reader=clone(checks,'market_checks',{'_request'})['_request']
    staged=clone(route,'dispatcher',{'_leg','_order_measure','_match_impacts'},
        _route=stamped['_route'],_impact=stamped['_impact'],
        route_preview=SimpleNamespace(**(vars(preview)|enriched)))
    original=route._leg
    token,_=runpy.run_path(str(HERE.parent/'fixture/fixture.py'))['build'](time.time(),time.monotonic_ns())
    assert module['migration'].canonical_pump_address(token) is True
    bridged=replace(token,quote_mint=module['WSOL'],pair=POOL,migration_pool=POOL)
    assert module['migration'].canonical_pump_address(bridged) is True

    def sample(method,amount):
        if method=='Build':
            return direct_build(False,amount,amount,OWNER,program=token.token_program)
        s=str(amount)
        leg=dict(inputMint=asset,outputMint=token.mint,ammKey=token.pair,label='Pump.fun Amm',inAmount=s,outAmount=s)
        return dict(inputMint=asset,outputMint=token.mint,inAmount=s,outAmount=s,swapMode='ExactIn',
                    otherAmountThreshold=str(amount*9926//10000),slippageBps=74,router='metis',
                    priceImpact=Decimal('0.25'),routePlan=[dict(bps=10000,swapInfo=leg)])

    def hop(src,dst,pool,label='Raydium CLMM',raw=500000,out=500000,bps=10000):
        return dict(bps=bps,swapInfo=dict(inputMint=src,outputMint=dst,ammKey=pool,label=label,
                                           inAmount=str(raw),outAmount=str(out)))

    results={}
    cases=[]
    def add(name,legacy,cause=None,*,method='Order',amount=750000,changes=None,alter=None,c=token):
        d=sample(method,amount)
        d.update(changes or {})
        if alter:alter(d)
        module['envelope'](d,method=='Build')
        assert [module['valid_units'](d[k]) for k in ('inAmount','outAmount')]==[amount,amount]
        assert 0<module['valid_units'](d['otherAmountThreshold'])<=amount
        assert d['inputMint']==asset and d['outputMint']==c.mint
        cases.append((name,method,c,amount,d,legacy,cause))

    add('control_order','clear')
    add('change_router','entry_route_refused',Cause.PROVIDER,changes=dict(router='other'))
    add('error_field','entry_route_refused',Cause.PROVIDER,changes=dict(errorCode=0))
    add('empty_plan','entry_route_refused',Cause.NO_PLAN,changes=dict(routePlan=[]))
    add('short_input','entry_route_refused',Cause.ACCOUNTING,
        alter=lambda d:d['routePlan'][0]['swapInfo'].update(inAmount='749999'))
    add('net_mismatch','entry_route_refused',Cause.OUTPUT,
        alter=lambda d:d['routePlan'][0]['swapInfo'].update(outAmount='749999'))
    add('wrong_key','entry_wrong_pool',Cause.POOL_KEY,
        alter=lambda d:d['routePlan'][0]['swapInfo'].update(ammKey=POOL))
    add('wrong_label','entry_wrong_pool',Cause.POOL_LABEL,
        alter=lambda d:d['routePlan'][0]['swapInfo'].update(label='Other'))
    half=hop(asset,token.mint,token.pair,'Pump.fun Amm',375000,375000,5000)
    add('two_same_halves','entry_wrong_pool',Cause.POOL_PORTIONS,changes=dict(routePlan=[half,deepcopy(half)]))
    for sign in ('','-'):
        add('order_'+('negative' if sign else 'positive')+'_cap','clear',changes=dict(priceImpact=Decimal(sign+'1.0')))
        add('order_'+('negative' if sign else 'positive')+'_over','entry_impact',Cause.ORDER_LIMIT,
            changes=dict(priceImpact=Decimal(sign+'1.01')))
        add('build_'+('negative' if sign else 'positive')+'_over','entry_impact',Cause.BUILD_LIMIT,
            amount=500000,method='Build',changes=dict(priceImpactPct=sign+'0.0101'))
    add('signed_mirror_disagreement_over','entry_impact',Cause.MIRROR_LIMIT,
        changes=dict(priceImpact=Decimal('0.25'),priceImpactPct='-0.011'))
    add('decimal_one_plus','entry_impact',Cause.PRECISE_LIMIT,
        changes=dict(priceImpact=Decimal('1.00000000000000001')))
    add('only_ratio_over','entry_impact',Cause.ORDER_LIMIT,changes=dict(priceImpactPct='0.011'),
        alter=lambda d:d.pop('priceImpact'))
    add('wrong_key_over','entry_wrong_pool',Cause.POOL_KEY,changes=dict(priceImpact=Decimal('1.01')),
        alter=lambda d:d['routePlan'][0]['swapInfo'].update(ammKey=POOL))
    add('wrong_key_over_precise','entry_impact',Cause.PRECISE_LIMIT,changes=dict(priceImpact=Decimal('1.00000000000000001')),
        alter=lambda d:d['routePlan'][0]['swapInfo'].update(ammKey=POOL))
    add('unset_impact','entry_impact_unknown',alter=lambda d:d.pop('priceImpact'))
    add('build_at_cap','clear',method='Build',amount=500000,changes=dict(priceImpactPct='0.01'))
    add('build_nonlegacy_metric','entry_preview_refused',method='Build',amount=500000,
        changes=dict(priceImpactPct='0.005',priceImpact=2))
    add('build_over_missing_decoder_inputs','entry_impact',Cause.BUILD_LIMIT,method='Build',amount=500000,
        changes=dict(priceImpactPct='0.011'),alter=lambda d:d.pop('swapInstruction'))
    add('build_under_missing_decoder_inputs','entry_preview_refused',method='Build',amount=500000,
        changes=dict(priceImpactPct='0.009'),alter=lambda d:d.pop('swapInstruction'))
    add('build_ratio_invalid','entry_impact_unknown',method='Build',amount=500000,
        changes=dict(priceImpactPct='1.001'))
    x,a,b,z=['1'*31+s for s in '2468']
    ws=module['WSOL']
    lead=hop(asset,x,a)
    mid=hop(x,ws,b)
    audited=hop(ws,token.mint,bridged.pair,'Pump.fun Amm')
    def detour(name,why,steps,legacy='entry_response'):
        add(name,legacy,why,changes=dict(routePlan=steps),c=bridged,amount=500000)
    detour('extra_hop_shape',Cause.DETOUR_SHAPE,[lead,audited])
    detour('out_of_order',Cause.DETOUR_HOP,[mid,lead,audited])
    detour('conserved_extra',Cause.DETOUR_ACCOUNTED,[lead,mid,audited])
    split=[hop(asset,ws,z,raw=250000,out=250000,bps=5000),
           hop(asset,x,a,raw=250000,out=250000,bps=5000),hop(x,ws,b,raw=250000,out=250000),audited]
    detour('conserved_split',Cause.DETOUR_ACCOUNTED,split)
    detour('split_unusable',Cause.DETOUR_SPLIT,[*split[:2],dict(split[2],bps=9999),audited])
    detour('split_extra_pool',Cause.POOL_KEY,[*split[:3],hop(ws,token.mint,a,'Pump.fun Amm')],'entry_wrong_pool')
    detour('split_extra_label',Cause.POOL_LABEL,[*split[:3],hop(ws,token.mint,bridged.pair,'Other')],'entry_wrong_pool')
    detour('split_not_conserved',Cause.ACCOUNTING,
           [*split[:2],hop(x,ws,b,raw=250001,out=250000),audited],'entry_route_refused')

    async def invoke(fn,c,method,raw,payload):
        calls=[]
        async def synthetic(*args,**kw):
            assert not calls and kw['params']['amount']==str(raw)
            calls.append(True)
            return deepcopy(payload)
        start=time.monotonic_ns()
        status='clear'
        cause=None
        with module['capture_split']() as codes:
            try:
                _,minimum,impact=await fn(NoTransport(),route._Pace(),c,asset,c.mint,raw,
                    method=method,point=OWNER,usdc=1.,reference_guard=lambda *_:True,
                    request=synthetic,deadline=time.monotonic()+20,start_ns=start,
                    deadline_ns=start+20_000_000_000)
                assert minimum>0 and impact<=1
            except checks.Unavailable as err:
                status='entry '+str(err)
                cause=read(err)
        assert len(calls)==1
        return status,('clear' if status=='clear' else module['explain'](status,codes)),cause

    for name,method,c,amount,d,legacy,why in cases:
        a,b,original_tag=await invoke(original,c,method,amount,d)
        first,second,extra=await invoke(staged['_leg'],c,method,amount,d)
        assert original_tag is None and a==first and b==second==legacy,(name,b,second)
        assert extra is why,(name,extra,why)
        expected=detail(extra,'entry',legacy)
        assert expected==('unknown' if why is None else why.value)
        results[name]=dict(original=legacy,diagnostic=expected)

    for fetch,why in [(checks._request,None),(reader,Cause.NONOBJECT)]:
        doc=LocalDocument(module)
        try:
            await fetch(doc,'GET',checks.QUOTE,ttl=8)
        except checks.Unavailable as err:
            assert not doc.rejects
            assert read(err) is why and str(err)=='invalid response'
            assert module['explain']('entry '+str(err),[])=='entry_response'
        else:
            raise AssertionError('expected rejection')
    results['nonobject']=dict(original='entry_response',diagnostic=Cause.NONOBJECT.value)
    # Existing dispatcher catches the exception and normally discards its provenance.
    # Recreate that exact boundary on independent artificial refusals. The client
    # cannot open a socket or execute a request. No quote bodies leave this scope.
    caught={}
    for name,method,c,amount,d,legacy,why in cases:
        if why is None:
            continue
        records=[]
        dispatch=observe_exception(route,staged['_leg'],records,OWNER)
        calls=[]
        async def document(*args,**kwargs):
            assert not calls
            calls.append(True)
            return deepcopy(d)
        plan=route.Plan(amount/1_000_000,.1)
        with module['capture_split']() as flags:
            row=await dispatch(NoTransport(),c,plan,method=method,usdc=1.,
                               reference_guard=lambda *_:True,request=document)
        assert records==[('entry',why)] and calls==[True],name
        assert row.quote_full is False and row.entry_quote_raw is None and row.return_quote_raw is None
        side,cause=records[0]
        code=module['explain'](row.quote_status,flags)
        assert code==legacy and row.quote_status.startswith('entry ')
        packet=module['Pair'](method.lower(),amount,100,100)
        packet.start('entry',method.lower(),74 if method=='Order' else 75,amount,101,101)
        packet.receive('entry',amount,int(d['outAmount']),int(d['otherAmountThreshold']),102,102)
        original_header=packet.fail('entry_refused',code)
        assert set(original_header)=={'method','bps','amount','event','reason'}
        assert original_header['reason']==code and detail(cause,side,code)==why.value
        caught[name]=why.value
    for bad in (None,True,'router_error',{},'untrusted unusual label'):
        assert detail(bad,'entry','entry_route_refused')=='unknown'
    assert detail(Cause.POOL_KEY,'exit','entry_wrong_pool')=='unknown'
    assert detail(Cause.POOL_KEY,'entry','entry_response')=='unknown'
    assert detail(Cause.POOL_KEY,'exit','exit_wrong_pool')==Cause.POOL_KEY.value
    assert len({x for group in proposal['ALLOWED'].values() for x in group})==len(Cause)
    return dict(cases=results,cause_count=len(Cause),annotated_raise_sites=len(TAGS),
                checked_original_catch=len(caught),same_messages=True,same_outcomes=True,synthetic_only=True,
                no_request_transport=True,untrusted_tags_held=7)
