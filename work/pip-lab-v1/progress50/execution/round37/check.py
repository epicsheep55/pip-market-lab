"""Portable PIP-357 fixture replay. Requires only this file and Corpus.json."""
import __future__, argparse, ast, json, math, re, sys
from collections import Counter
from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
CORPUS="3a92d36621012aa3911f2583ca6c919da4ad49fdf26486c84cae995724387175"
ORIGINAL="2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"
U="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
W="So11111111111111111111111111111111111111112"
RAY=("Raydium","Raydium CLMM","Raydium CP")


class Unavailable(Exception):
    pass


class BridgeMismatch(Unavailable):
    def __init__(self,why,*,clmm_detour):
        super().__init__(why)
        self.clmm_detour=clmm_detour


def unique(items):
    obj=dict(items)
    if len(obj)!=len(items):
        raise ValueError("duplicate property")
    if set(obj)=={"$decimal"}:
        return Decimal(obj["$decimal"])
    return obj


def pinned(path,digest):
    content=path.read_bytes()
    if sha256(content).hexdigest()!=digest:
        raise ValueError("unexpected file digest: "+path.name)
    return content


def canonical(value):
    digits="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    if type(value) is not str or not 32<=len(value)<=44:
        return False
    total=0
    for c in value:
        if c not in digits:return False
        total=total*58+digits.index(c)
    return len(value)-len(value.lstrip("1"))+(total.bit_length()+7)//8==32


def isolate(path,digest):
    """For reviewed source only. Never import the supplied application."""
    parsed=ast.parse(pinned(path,digest))
    names={"_impact","_route","_raw","_reject_split_detour"}
    if digest!=ORIGINAL:names.add("_screen_metadata")
    parts=[n for n in parsed.body if type(n) is ast.FunctionDef and n.name in names]
    if len(parts)!=len(names) or {n.name for n in parts}!=names:
        raise ValueError("expected one reviewed function per check")
    for fn in parts:
        if fn.decorator_list or fn.args.defaults or any(fn.args.kw_defaults):
            raise ValueError("unexpected function shape")
        for n in ast.walk(fn):
            if isinstance(n,(ast.Import,ast.ImportFrom,ast.AsyncFunctionDef,ast.Await,ast.Global,
                             ast.Nonlocal,ast.Yield,ast.YieldFrom,ast.ClassDef)):
                raise ValueError("unexpected dependency")
            if isinstance(n,ast.Attribute) and n.attr.startswith("__"):
                raise ValueError("unexpected attribute")
    primitives=(type,dict,str,list,tuple,bool,len,int,float,min,max,sum,abs,zip,
                all,any,iter,next,set,enumerate,isinstance,ValueError,TypeError,ArithmeticError)
    shared=dict(__builtins__={f.__name__:f for f in primitives},Decimal=Decimal,
                localcontext=localcontext,re=re,math=math,USDC=U,WSOL=W,
                _RAYDIUM=RAY,_DEXES={"pumpswap":("Pump.fun Amm",),"raydium":RAY},
                _BridgeMismatch=BridgeMismatch,Unavailable=Unavailable,mint_address=canonical,
                _impact_text=lambda n:"impact limit",MAX_SLIPPAGE_PCT=1)
    code=compile(ast.Module(parts,[]),"<reviewed arithmetic>","exec",
                 flags=__future__.annotations.compiler_flag,dont_inherit=True)
    exec(code,shared)
    return shared


def check_leg(api,c,q,a,b,raw,labels,prior=False):
    if type(q) is not dict:
        return False,"incomplete"
    if (q.get("router")!="metis" or q.get("swapMode")!="ExactIn" or
            (q.get("inputMint"),q.get("outputMint"),q.get("inAmount"))!=(a,b,str(raw))):
        return False,"identity"
    output=api["_raw"](q.get("outAmount"))
    minimum=api["_raw"](q.get("otherAmountThreshold"))
    bps=q.get("slippageBps")
    if (type(bps) is not int or not 0<=bps<=75 or minimum>output or minimum*10000<output*9925
        or abs(minimum*10000-output*(10000-bps))>=10000):
        return False,"minimum"
    impact=api["_impact"](q)
    try:
        api["_route"](c,q,a,b,raw,output)
    except BridgeMismatch:
        if prior and 0<=impact<=1:
            return True,"rejected_alternative"
        raise
    if prior:
        raise ValueError("prior attempt should have been a classified mismatch")
    if not 0<=impact<=1:
        return False,"cap"
    if "_screen_metadata" in api:
        result=api["_screen_metadata"](q,a,b,raw,output,labels)
        if result is not None:
            raise ValueError("metadata API did not return None")
    return True,minimum


def verdict(api,row):
    labels={}
    c=SimpleNamespace(**row["candidate"])
    raw=row["quantity"]
    if type(raw) is not int or not 0<raw<2**64:raise ValueError("bad fixture quantity")
    for side,a,b in (("buy",U,c.mint),("sale",c.mint,U)):
        prior=row["prior_"+side]
        if prior is not None:
            status=check_leg(api,c,prior,a,b,raw,labels,prior=True)
            if status!=(True,"rejected_alternative"):
                raise ValueError("prior attempt is ineligible")
        try:
            ok,value=check_leg(api,c,row[side],a,b,raw,labels)
        except Unavailable:
            return "hold",side
        if not ok:return "hold",side
        raw=value
    return "keep","both"


def run(path,digest):
    document=json.loads(pinned(HERE/"Corpus.json",CORPUS),object_pairs_hook=unique)
    if document["original_sha256"]!=ORIGINAL or not document["synthetic_only"]:
        raise ValueError("corpus scope")
    api=isolate(path,digest)
    cases=document["cases"]
    results={}
    mismatch=[]
    totals=Counter()
    groups=Counter()
    for reverse in (False,True):
        for row in (reversed(cases) if reverse else cases):
            name=row["id"]
            before=deepcopy(row)
            expected=row["expect"]
            if digest==ORIGINAL:expected="hold" if row["kind"]=="original_hold" else "keep"
            try:
                result,stage=verdict(api,row)
            except (ArithmeticError,TypeError,IndexError,ValueError,KeyError,AttributeError,Unavailable) as ex:
                result,stage="error",type(ex).__name__
            if row!=before:raise ValueError("mutated input "+name)
            if reverse:
                if results[name]!=(result,stage):raise ValueError("order dependence "+name)
                continue
            if name in results:raise ValueError("duplicate scenario id")
            results[name]=(result,stage)
            totals[result]+=1
            groups[row["kind"]+"_"+result]+=1
            if expected!=result:
                mismatch.append(dict(id=name,kind=row["kind"],expected=expected,got=result,stage=stage))
    return dict(study="PIP-357",synthetic=True,observations=0,live_authority=False,approved=0,
                mode="original" if digest==ORIGINAL else "patched",source_sha256=digest,
                corpus_sha256=CORPUS,cases=len(cases),distinct_inputs=document["distinct_inputs"],
                matched=len(cases)-len(mismatch),forward_reverse_agree=True,counts=totals,
                groups=groups,failures=mismatch,owners=document["owners"])


if __name__=="__main__":
    if not (sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12) and __debug__):
        raise SystemExit("use Python 3.12 -B -I -S")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate",type=Path,required=True)
    parser.add_argument("--sha256",required=True)
    args=parser.parse_args()
    result=run(args.candidate,args.sha256.lower())
    print(json.dumps(result,sort_keys=True,indent=2))
    raise SystemExit(bool(result["failures"]))
