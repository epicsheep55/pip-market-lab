"""Artificial Build pair. No network, instructions, real point, account or app imports."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as NS
import re

BASE = Path(__file__).resolve().parent
SRC = BASE.parents[1] / 'operator/trial02'
PIN = {
    'agents/common':'5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1',
    'agents/proof':'74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b',
    'data/entry_quotes':'2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c',
    'data/route_preview':'efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b',
    'live/admission':'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea',
    'live/routes':'28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047'
}


def extract(module, names):
    source = (SRC / (module+'.py')).read_bytes()
    if sha256(source).hexdigest() != PIN[module]:
        raise ValueError('trial02 source changed')
    nodes = []
    for n in ast.parse(source).body:
        label = n.targets[0].id if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) else getattr(n,'name','')
        if label in names.split():
            if label == 'measure':
                n.body = [x for x in n.body if not isinstance(x, ast.ImportFrom)]
            nodes.append(n)
    assert len(nodes) == len(names.split())
    assert not any(isinstance(x,(ast.Import,ast.ImportFrom)) for n in nodes for x in ast.walk(n))
    return compile('from __future__ import annotations\n'+ast.unparse(ast.Module(nodes,[])), '<'+module+'>','exec')


PARTS = [
    extract('agents/common','number fresh'),
    extract('agents/proof','MIGRATION_TTL migration_problem impact_text'),
    extract('live/admission','validate_route_price'),
    extract('live/routes','_BUILD_FIELDS'),
    extract('data/route_preview','SLIP eligible params priced measure ImpactLimit'),
    extract('data/entry_quotes','_GAP _BATCH_SECONDS _RAYDIUM _DEXES _BridgeMismatch _raw _route _leg clear_quote enrich_quotes')
]
ASSET, POOL, UNIT, POINT = 'fixture_asset','fixture_pool','fixture_unit','dummy_non_address'


class Unavailable(Exception):
    pass


class Blocked(Exception):
    pass


def require(ok, why):
    if not ok:
        raise Blocked(why)


class Guard:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *args):
        return False


def body(src, dst, raw):
    hop = dict(inputMint=src,outputMint=dst,ammKey=POOL,label='Pump.fun Amm',
               inAmount=str(raw),outAmount=str(raw))
    return dict(transactionVersion=0,inputMint=src,outputMint=dst,inAmount=str(raw),
                outAmount=str(raw),otherAmountThreshold=str((raw*9925+9999)//10000),
                priceImpactPct='0',slippageBps=75,swapMode='ExactIn',
                routePlan=[dict(bps=10000,percent=100,swapInfo=hop)])


def run(*, edit=None, latency=(.1,.1), decode=(0,0), age=0, rate=1, decimals=6, price=1):
    now = Decimal('1000')
    sent, observed, measured = [], [], []
    def tick():
        return float(now)
    async def advance(seconds):
        nonlocal now
        now += Decimal(str(round(seconds,9)))
    class DummyClient:
        params = headers = {}
        auth = None
        def build_request(self, *args):
            return NS(headers={})
    async def request(client, method, route, *, ttl, auth, params):
        i = len(sent)
        assert i < 2 and route == 'inert_build' and auth is None and ttl == 8 and method == 'GET'
        assert params['taker'] == POINT and params['slippageBps'] == '75'
        raw = int(params['amount'])
        src, dst = params['inputMint'],params['outputMint']
        assert (src,dst) == ((UNIT,ASSET) if not i else (ASSET,UNIT))
        sent.append(tick())
        observed.append(raw)
        response = body(src,dst,raw)
        if edit:
            edit('entry' if not i else 'exit',response)
        await advance(latency[i])
        return response
    def parse_stub(data, point, src, dst, raw, slip, *, token_program):
        # No account, instruction or program verification. Enforce the tested public field subset.
        if (point != POINT or token_program != 'legacy' or not data.keys() <= env['_BUILD_FIELDS']
                or type(data.get('transactionVersion')) is not int or data['transactionVersion'] != 0
                or type(data.get('slippageBps')) is not int or data['slippageBps'] != slip):
            raise ValueError
        out = env['_raw'](data.get('outAmount'))
        m = env['_raw'](data.get('otherAmountThreshold'))
        if m != (out*(10000-slip)+9999)//10000:
            raise ValueError
        step = NS(pool=POOL,src=src,dst=dst,label='Pump.fun Amm',bps=10000)
        return NS(candidate_pools={POOL},plan=[step],minimum=m,out_amount=out)
    def measure(data,*args,**kwargs):
        nonlocal now
        try:
            minimum, impact = env['measure'](data,*args,**kwargs)
            measured.append(dict(at=sent[-1],input=observed[-1],expected=int(data['outAmount']),
                                 minimum=minimum,impact_pct=str(impact)))
            return minimum, impact
        finally:
            now += Decimal(str(decode[len(sent)-1]))
    env = dict(Decimal=Decimal,D=Decimal,localcontext=localcontext,re=re,USDC=UNIT,WSOL='base',
        TOKEN_PROGRAM='legacy',TOKEN_2022='new',DEXES='dummy_set',_COOL={},_PACING={},
        _Pace=lambda:NS(lock=Guard(),due=0),_request=request,Unavailable=Unavailable,Blocked=Blocked,
        parse_build=parse_stub,Plan=NS,MAX_ENTRY=1,MAX_SLIPPAGE_PCT=1,require=require,
        Intent=lambda mint,symbol,action,raw,mark,dp:NS(raw=raw,price=mark,buy=action=='BUY'),
        time=NS(monotonic=tick,time=tick),asyncio=NS(timeout=lambda t:Guard(),sleep=advance),
        mint_address=lambda v:v in (POOL, ASSET), canonical_pump_address=lambda c:c.pair==POOL,
        replace=lambda c,**kw:NS(**{**vars(c),**kw}))
    for code in PARTS:
        exec(code, env)
    env['route_preview'] = NS(BUILD='inert_build',eligible=env['eligible'],priced=env['priced'],
        params=env['params'],measure=measure,placeholder=lambda:POINT,ImpactLimit=env['ImpactLimit'])
    token = NS(source='live',symbol='LAB',mint=ASSET,pair=POOL,quote_mint=UNIT,dex_id='pumpswap',
        token_program='legacy',mint_check='verified',migration_verified=True,migration_source='invented',
        migration_at=tick()-age,migration_mint=ASSET,migration_pool=POOL,mint_decimals=decimals,
        price=price,quote_full=True,quote_at=1,exit_quote_at=2,entry_quote_raw=3,tokens_quote_raw=4,
        return_quote_raw=5)
    job = env['enrich_quotes'](DummyClient(), token, NS(amount=.5),preview=True,usdc=rate)
    try:
        job.send(None)
    except StopIteration as done:
        result = done.value
    else:
        raise RuntimeError('unexpected suspension')
    if result.quote_full:
        assert len(sent)==len(measured)==2
        assert [result.quote_at,result.exit_quote_at] == sent
        assert result.entry_quote_raw == observed[0] == 500000
        assert result.tokens_quote_raw == observed[1] == measured[0]['minimum']
        assert result.return_quote_raw == measured[1]['minimum']
    else:
        assert all(getattr(result,attr) is None for attr in
                   ('entry_quote_raw','tokens_quote_raw','return_quote_raw','quote_at','exit_quote_at'))
    return dict(synthetic=True,authority=False,decoder_stub=True,asset=ASSET,pool=POOL,
        decimals=decimals,usdc=rate,price=price,entry=measured[0] if measured else None,
        exit=measured[1] if len(measured)>1 else None,sent=sent,observed_inputs=observed,
        finished=tick(),full=result.quote_full,reason=result.quote_status)


def check():
    def refusal(side):
        return run(edit=lambda key,row:row.update(priceImpactPct='0.0101') if key==side else None)
    result = dict(pair=run(),buy_refused=refusal('entry'),sale_refused=refusal('exit'))
    assert [r['full'] for r in result.values()] == [True,False,False]
    assert [len(r['sent']) for r in result.values()] == [2,1,2]
    return result
