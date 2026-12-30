"""PIP-389. Offline ordinary-order arithmetic on a single synthetic contradiction."""
import __future__, ast, json, re
from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3] / "steps/screen"
PINS = {"before":"2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
        "strict":"b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496"}
U = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
W = "So11111111111111111111111111111111111111112"
T,P,B = ["1"*31+n for n in "234"]


class Refusal(Exception):
    pass


def fixture():
    def hop(a,b,x,y,p,label):
        return dict(bps=10000,percent=100,swapInfo=dict(inputMint=a,outputMint=b,
                    inAmount=str(x),outAmount=str(y),ammKey=p,label=label))

    def quote(a,b,x,y,steps):
        return dict(router="metis",swapMode="ExactIn",inputMint=a,outputMint=b,
                    inAmount=str(x),outAmount=str(y),otherAmountThreshold=str(y*9926//10000),
                    slippageBps=74,priceImpact=0.25,routePlan=steps)

    buy = quote(U,T,500000,1000000,[hop(U,W,500000,800000,B,"Raydium"),
                                   hop(W,T,800000,1000000,P,"Pump.fun Amm")])
    sale = quote(T,U,992600,496300,[hop(T,W,992600,794080,P,"Pump.fun Amm"),
                                   hop(W,U,794080,496300,B,"Raydium")])
    buy["routePlan"][0]["percent"] = 99.99
    return dict(quantity=500000,candidate=dict(mint=T,pair=P,dex_id="pumpswap",quote_mint=W),
                buy=buy,sale=sale)


def isolate(stage):
    raw = (ROOT/stage/"data/entry_quotes.py").read_bytes()
    assert sha256(raw).hexdigest() == PINS[stage]
    src = ast.parse(raw)
    strict = stage=="strict"
    names={"_raw","_impact","_route","_reject_split_detour"}
    if strict:
        names.add("_screen_metadata")
    helpers = [n for n in src.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert len(helpers) == len(names)
    statements = {s.lineno:s for s in ast.walk(src) if isinstance(s,ast.stmt)}
    assert statements[22].value.value == 2.1
    assert ast.unparse(statements[332 if strict else 261]) == "pace.due = time.monotonic() + _GAP"
    buy,gate,sale = (481,486,490) if strict else (406,411,415)
    assert statements[buy].value.value.func.id == statements[sale].value.value.func.id == "_leg"
    assert ast.unparse(statements[gate].test) == "impact > MAX_SLIPPAGE_PCT"
    assert isinstance(statements[gate].body[0],ast.Return)
    assert statements[sale].value.value.args[5].id=="tokens"
    leg, = [n for n in src.body if getattr(n,"name",None)=="_leg"]
    start,stop = (376,394) if strict else (305,323)
    body = [s for s in leg.body if start<=s.lineno<stop]
    assert len(body)==8 and ast.unparse(body[-1])=="impact = _impact(data)"
    body += statements[stop].body
    if strict:
        assert statements[427].value.func.id == "_screen_metadata"
        body.append(statements[427])
    body.append(statements[428 if strict else 354])
    check = ast.parse("def decoded(c,data,src,dst,raw,labels,at): pass").body[0]
    check.body = body
    module = ast.Module(helpers+[check],[])
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom,ast.AsyncFunctionDef,ast.Await)) for n in ast.walk(module))
    assert not any(n.decorator_list for n in module.body)
    allowed=(type,str,int,bool,dict,set,tuple,list,float,len,abs,sum,zip,iter,next,any,all,
             isinstance,enumerate,ValueError,TypeError)
    env=dict(__builtins__={f.__name__:f for f in allowed},Decimal=Decimal,localcontext=localcontext,
             USDC=U,WSOL=W,re=re,Unavailable=Refusal,MAX_SLIPPAGE_PCT=1.0,
             _DEXES={"pumpswap":("Pump.fun Amm",)},_RAYDIUM=("Raydium","Raydium CLMM","Raydium CP"),
             mint_address=lambda v:v==B)
    exec(compile(module,"<pinned ordinary arithmetic>","exec",flags=__future__.annotations.compiler_flag),env)
    return env["decoded"]


def replay(fn,row):
    c=SimpleNamespace(**row["candidate"])
    qty=row["quantity"]
    labels={}
    results=[]
    for side,a,b in (("buy",U,T),("sale",T,U)):
        data=json.loads(json.dumps(row[side]),parse_float=Decimal)
        try:
            _,qty,impact=fn(c,data,a,b,qty,labels,0)
        except Refusal as e:
            assert side=="buy" and not labels and str(e)=="conflicting route percentage"
            return dict(outcome="buy_hold",reason=str(e),legs=results,requests=1)
        assert impact==0.25 and impact<=1
        results.append(dict(side=side,minimum=qty,impact=impact))
    return dict(outcome="pair",legs=results,requests=2)


def check():
    bad=fixture()
    clean=deepcopy(bad)
    clean["buy"]["routePlan"][0]["percent"]=100
    before,strict=map(isolate,("before","strict"))
    original=replay(before,bad)
    control=replay(strict,clean)
    changed=replay(strict,bad)
    assert original==control==replay(before,clean)
    assert [v["minimum"] for v in original["legs"]]==[992600,492627]
    assert original["requests"]-changed["requests"]==1
    return dict(synthetic=True,fixture=bad,control_change="Set buy.routePlan[0].percent to 100.",
                before=original,strict=changed,clean_both=control,requests_saved=1,
                next_ready_buy_seconds={"before":4.2,"strict":2.1},
                assumptions="Same ready queue, idle initial pacer, zero response latency, no retries or cooldowns. Synthetic bridge key only.",
                real_requests=0)


if __name__=="__main__":
    print(json.dumps({k:v for k,v in check().items() if k!="fixture"},sort_keys=True))
