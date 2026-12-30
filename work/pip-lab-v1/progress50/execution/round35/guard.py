"""PIP-349 offline paired price evidence. No request path or account interface."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
import re
import runpy
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
IMPACT = runpy.run_path(str(HERE/"fee_room/rule.py"))["check"]
U="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
W="So11111111111111111111111111111111111111112"
RAY=("Raydium","Raydium CLMM","Raydium CP")


class Unavailable(Exception):
    pass


def _isolate():
    root=HERE.parents[4]
    code=(root/"outputs/crypto_consensus/data/entry_quotes.py").read_bytes()
    proof=(HERE.parents[2]/"watch_lots/match.py").read_bytes()
    if sha256(code).hexdigest()!="2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c":
        raise ValueError("public order source changed")
    if sha256(proof).hexdigest()!="128ef0d823a3e428bf096da68112a20183bbcb884019a334b1276d49f15fec94":
        raise ValueError("address rule changed")
    names=("_BridgeMismatch","_raw","_impact","_reject_split_detour","_route")
    nodes=ast.parse(code).body
    parts=[n for n in nodes if getattr(n,"name",None) in names]
    assert tuple(n.name for n in parts)==names and all(not n.decorator_list for n in parts)
    canonical,=[n for n in ast.parse(proof).body if getattr(n,"name",None)=="canonical"]
    # Only the synchronous checks after decoding and before retry handling.
    order,=[n for n in nodes if getattr(n,"name",None)=="_leg"]
    body=[n for n in order.body if 305<=n.lineno<=323 and not isinstance(n,ast.Try)]
    assert len(body)==8 and ast.unparse(body[-1])=="impact = _impact(data)"
    template=ast.parse("def decoded(c,data,src,dst,raw):\n _route(c,data,src,dst,raw,out)\n return minimum,impact").body[0]
    template.body=body+template.body
    env=dict(Decimal=Decimal,localcontext=localcontext,MAX_SLIPPAGE_PCT=1,
             Candidate=NS,Unavailable=Unavailable,USDC=U,WSOL=W,re=re,
             _RAYDIUM=RAY,_DEXES={"pumpswap":("Pump.fun Amm",)},
             _impact_text=lambda value:"excess impact")
    exec(compile(ast.Module([canonical,*parts,template],[]),"<isolated price checks>","exec"),env)
    env["mint_address"]=env["canonical"]
    return env["decoded"],env["canonical"]


DECODE, ADDRESS=_isolate()


def _extra(data, side, labels):
    issues=list(IMPACT(data,side))
    source=data["inputMint"]
    target=data["outputMint"]
    gross_in=gross_out=0
    for item in data["routePlan"]:
        leaf=item["swapInfo"]
        pool,label=leaf["ammKey"],leaf["label"]
        if labels.setdefault(pool,label)!=label:
            issues.append(side+"_pool_label_conflict")
        percent=item.get("percent")
        if percent is not None and (type(percent) is not int or percent*100!=item["bps"]):
            issues.append(side+"_weight_unresolved")
        if leaf["inputMint"]==source:
            gross_in+=int(leaf["inAmount"])
        if leaf["outputMint"]==target:
            gross_out+=int(leaf["outAmount"])
    request=int(data["inAmount"])
    fee=data.get("platformFee")
    if fee is not None and "amount" in fee:
        declared=fee["amount"]
        # Infer which balance was reduced from the reconciled path. Never
        # count a fee twice or infer its dollar value from the provider label.
        observed=request-gross_in if request!=gross_in else gross_out-int(data["outAmount"])
        if gross_in==request and observed>0 and data.get("feeMint")==source:
            issues.append(side+"_fee_units_unresolved")
        if type(declared) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}",declared):
            declared=int(declared)
        if type(declared) is not int or declared!=observed:
            issues.append(side+"_explicit_fee_conflict")
    return issues


def audit(candidate,buy,sale,quantity):
    """Compare necessary structural checks only. No timestamp, market or vote result."""
    issues=[]
    original=False
    try:
        c=NS(**candidate)
        if (not ADDRESS(c.mint) or not ADDRESS(c.pair) or len({U,W,c.mint,c.pair})!=4
            or c.dex_id!="pumpswap" or c.quote_mint not in (U,W)
            or type(quantity) is not int or not 0<quantity<2**64):
            raise ValueError("fixture")
        labels={}
        side="buy"
        for side,data,src,dst in (("buy",buy,U,c.mint),("sale",sale,c.mint,U)):
            if type(data) is not dict:
                raise ValueError("missing leg")
            quantity,impact=DECODE(c,data,src,dst,quantity)
            if impact>1:
                raise Unavailable("impact")
            issues.extend(_extra(data,side,labels))
        original=True
    except (Unavailable,ArithmeticError,ValueError,AttributeError,TypeError,KeyError,IndexError):
        issues.append(locals().get("side","fixture")+"_blocked")
    return dict(original_pair=original,retained_pair=original and not issues,
                issues=issues,approval_granted=False,forward_trades=0)
