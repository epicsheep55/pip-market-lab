"""One invented pair, pinned arithmetic and route checks only. No application imports."""
import __future__,ast,hashlib,json,sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from decimal import Decimal,localcontext
import re
HERE=Path(__file__).resolve().parent
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
assert sys.version_info[:2]==(3,12)
U="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
W="So11111111111111111111111111111111111111112"
TOKEN,POOL,R1,R2=("1"*31+c for c in "2345")
PUMP="Pump.fun Amm"
class Refused(Exception):
    pass
class Bridge(Refused):
    def __init__(self,reason,**kwargs):
        super().__init__(reason)

def address(value):
    # Each isolated invented key encodes 31 leading zero bytes and one nonzero byte.
    return type(value) is str and value in (TOKEN,POOL,R1,R2,U,W)

def fragments():
    path=HERE.parents[5]/"outputs/crypto_consensus/data/entry_quotes.py"
    raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()=="2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"
    nodes=ast.parse(raw).body
    selected=[n for n in nodes if (type(n) is ast.FunctionDef and n.name in
              ("_raw","_impact","_route","_reject_split_detour")) or
              (type(n) is ast.Assign and n.lineno in (26,27))]
    assert len(selected)==6
    leg=next(n for n in nodes if type(n) is ast.AsyncFunctionDef and n.name=="_leg")
    body=[n for n in leg.body if 305<=n.lineno<=322]
    assert [n.lineno for n in body]==[305,308,311,314,315,316,318,322]
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom,ast.Await)) for stmt in selected+body for n in ast.walk(stmt))
    code=lambda seq:compile(ast.Module(seq,[]),"<pinned public route conditions>","exec",
                            flags=__future__.annotations.compiler_flag,dont_inherit=True)
    names=("type","set","len","int","str","any","list","isinstance","dict","tuple",
           "zip","sum","abs","next","iter","all","enumerate","float")
    import builtins
    scope=dict(__builtins__={n:getattr(builtins,n) for n in names},USDC=U,WSOL=W,mint_address=address,
               Unavailable=Refused,_BridgeMismatch=Bridge,Decimal=Decimal,re=re,
               localcontext=localcontext,MAX_SLIPPAGE_PCT=1.)
    exec(code(selected),scope)
    return scope,code(body)

SCOPE,PRE=fragments()
def original(c,buy,sale,size=500000):
    for q,src,dst in ((buy,U,c["mint"]),(sale,c["mint"],U)):
        env=dict(SCOPE,data=q,src=src,dst=dst,raw=size)
        try:
            exec(PRE,env)
            SCOPE["_route"](SimpleNamespace(**c),q,src,dst,size,env["out"])
            if env["impact"]>1:
                return False
            size=env["minimum"]
        except (Refused,TypeError,KeyError,ValueError):
            return False
    return True

def hop(src,dst,amount,out,pool,label,bps=10000):
    return dict(bps=bps,swapInfo=dict(inputMint=src,outputMint=dst,
        inAmount=str(amount),outAmount=str(out),ammKey=pool,label=label))
def leg(src,dst,n,out,steps):
    return dict(inputMint=src,outputMint=dst,inAmount=str(n),outAmount=str(out),
                otherAmountThreshold=str(out-out*74//10000),slippageBps=74,
                router="metis",swapMode="ExactIn",priceImpact=0,routePlan=steps)
def pair():
    c=dict(mint=TOKEN,pair=POOL,dex_id="pumpswap",quote_mint=W)
    buy=leg(U,TOKEN,500000,1000000,[
        hop(U,W,500000,100000,R1,"Raydium"),hop(W,TOKEN,100000,1000000,POOL,PUMP)])
    sale=leg(TOKEN,U,992600,500000,[
        hop(TOKEN,W,992600,98000,POOL,PUMP),hop(W,U,98000,500000,R1,"Raydium")])
    return c,buy,sale

def cases():
    yield "ordinary",pair(),True,True
    c,b,s=pair()
    s["routePlan"][-1]["swapInfo"]["ammKey"]=R2
    yield "different reverse bridge",(c,b,s),True,True
    for name,pool,label,retained in (("valid bridge split",R2,"Raydium CLMM",True),
            ("repeated bridge",R1,"Raydium",True),
            ("conflicting bridge venue",R1,"Raydium CLMM",False)):
        c,b,s=pair()
        b["routePlan"][:1]=[hop(U,W,250000,50000,R1,"Raydium",5000),
                            hop(U,W,250000,50000,pool,label,5000)]
        yield name,(c,b,s),True,retained
    venues=("Raydium","Raydium CLMM","Raydium CP")
    for fwd in venues:
        for rev in venues:
            if fwd==rev:
                continue
            c,b,s=pair()
            b["routePlan"][0]["swapInfo"]["label"]=fwd
            s["routePlan"][-1]["swapInfo"]["label"]=rev
            yield "cross-leg "+fwd+" to "+rev,(c,b,s),True,False
    for index in (1,2):
        for side in ("bridge","target"):
            i=(index==1)==(side=="target")
            for key,v,ok,kept in (
                ("percent",100,True,True),("percent",1,True,False),
                ("percent",False,True,False),("candidateSwaps",[],True,True),
                ("candidateSwaps",[{"other":1}],False,False),("bps",9900,False,False)):
                rows=pair()
                rows[index]["routePlan"][int(i)][key]=v
                yield (str(index)+" "+side+" "+key+" "+repr(v)),rows,ok,kept
        for key,v in (("ammKey",TOKEN),("ammKey",POOL),("ammKey",U),("ammKey",W),
                      ("label","Orca"),("inAmount","1"),("outAmount","1"),("inputMint",TOKEN)):
            rows=pair()
            rows[index]["routePlan"][index-1]["swapInfo"][key]=v
            yield str(index)+" bridge "+key+" "+str(v)[:4]+str(v)[-1],rows,False,False
        rows=pair()
        rows[index]["routePlan"].reverse()
        yield str(index)+" reverse path",rows,False,False
        rows=pair()
        q=rows[index]
        q["routePlan"]=[hop(q["inputMint"],q["outputMint"],int(q["inAmount"]),int(q["outAmount"]),POOL,PUMP)]
        yield str(index)+" missing SOL bridge",rows,False,False
    for field,collision in (("token",TOKEN),("USDC",U),("WSOL",W)):
        c,b,s=pair()
        c["pair"]=collision
        for item in (b["routePlan"][1],s["routePlan"][0]):
            item["swapInfo"]["ammKey"]=collision
        yield "candidate pool equals "+field,(c,b,s),True,False
    for index in (1,2):
        rows=pair()
        route=rows[index]["routePlan"]
        i=2-index
        bypass=route[i]["swapInfo"]
        half=hop(bypass["inputMint"],bypass["outputMint"],int(bypass["inAmount"])//2,
                 int(bypass["outAmount"])//2,POOL,PUMP,5000)
        route[i:i+1]=[half,deepcopy(half)]
        yield str(index)+" repeated audited pool",rows,False,False
        rows=pair()
        rows[index]["routePlan"][2-index]["swapInfo"]["ammKey"]=R2
        yield str(index)+" wrong audited pool",rows,False,False
        for asset_side in ("source","output"):
            rows=pair()
            q=rows[index]
            amount=int(q["outAmount"])//100
            mint=q["inputMint" if asset_side=="source" else "outputMint"]
            net=int(q["outAmount"])-amount
            q.update(feeBps=100,feeMint=mint,platformFee=dict(feeBps=100,feeMint=mint,amount=str(amount)),
                     outAmount=str(net),otherAmountThreshold=str(net-net*74//10000))
            if index==1:
                rows[2]["inAmount"]=rows[2]["routePlan"][0]["swapInfo"]["inAmount"]=q["otherAmountThreshold"]
            yield asset_side+" fee on gross output "+str(index),rows,True,asset_side=="output"
    c,b,s=pair()
    b.update(feeBps=0,feeMint=U,platformFee=dict(feeBps=0,feeMint=U,amount="100"))
    yield "zero platform bps positive amount",(c,b,s),True,False
    c,b,s=pair()
    b.update(feeBps=100,feeMint=U,platformFee=dict(feeBps=100,feeMint=U,amount="5001"))
    b["routePlan"][0]["swapInfo"]["inAmount"]="495000"
    yield "declared input fee differs from bridge debit",(c,b,s),True,False
    c,b,s=pair()
    b["routePlan"][1]["swapInfo"]["inAmount"]="99999"
    yield "lost intermediate unit",(c,b,s),False,False
    c,b,s=pair()
    s["inAmount"]=s["routePlan"][0]["swapInfo"]["inAmount"]="992599"
    yield "one fewer token unit returned",(c,b,s),False,False

def run():
    import_guard="--original" not in sys.argv
    if import_guard:
        sys.path.insert(0,str(HERE.parent))
        import guard
        sys.path.pop(0)
        assert (guard.U,guard.W)==(U,W)
    failures=[]
    counts=dict(fragment_accepted=0,fragment_rejected=0,excluded_candidate_aliases=0,
                original_accepted=0,original_rejected=0,retained=0,additional_holds=0)
    labels=set()
    fixtures=set()
    for name,rows,expected,strict in cases():
        before=deepcopy(rows)
        accepted=original(*rows)
        assert rows==before
        assert name not in labels,name
        labels.add(name)
        fingerprint=json.dumps(rows,sort_keys=True)
        assert fingerprint not in fixtures,name
        fixtures.add(fingerprint)
        counts["fragment_accepted" if accepted else "fragment_rejected"]+=1
        candidate=rows[0]
        fixture=len({candidate["mint"],candidate["pair"],U,W})==4
        if not fixture:
            counts["excluded_candidate_aliases"]+=1
        else:
            counts["original_accepted" if accepted else "original_rejected"]+=1
        if accepted!=expected: failures.append((name,"original",accepted,expected))
        if import_guard:
            result=guard.audit(*rows,500000)
            if result["retained_pair"]:
                counts["retained"]+=1
            elif accepted and fixture:
                counts["additional_holds"]+=1
            if (result["original_pair"] is not (accepted and fixture) or result["approval_granted"] is not False or
                result["forward_trades"]!=0 or (not fixture and result["issues"]!=["fixture_blocked"]) or
                (name.startswith("source fee") and not any(i.endswith("_fee_units_unresolved") for i in result["issues"])) or
                (strict is not None and result["retained_pair"] is not strict) or rows!=before):
                failures.append((name,"strict",result))
    print(json.dumps(dict(scenarios=len(labels),counts=counts,failed=failures,guard=import_guard,observations=0),indent=2))
    return int(bool(failures))
if __name__=="__main__":
    sys.exit(run())
