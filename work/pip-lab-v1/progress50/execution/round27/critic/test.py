"""Synthetic quotes and separately constructed expense records. Offline only."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json, sys
HERE=Path(__file__).resolve().parent
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
sys.path.insert(0,str(HERE.parent))
import handoff as api
sys.path.pop(0)

URL="https://api.jup.ag/swap/v2/order"
USD="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
PROG="TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
MINT,POOL,ALT=("1"*31+c for c in "234")
NAMES=("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN "
       "TG_SCANNER MIGRATION MACRO_CHIEF POSITION_SIZER SNIPER_EXEC EXIT_MANAGER").split()

def wire(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("ascii")
def digest(x):
    return sha256(wire(x)).hexdigest()

def fixture(no=False,principal=500000,lot_delta=0):
    def leg(at,src,dst,n,m):
        edge=dict(input_mint=src,output_mint=dst,input_raw=n,output_raw=m)
        return dict(**edge,at=at,expires_at=1050,mode="ExactIn",minimum_raw=m-m*74//10000,
                    slippage_bps=74,impact_pct="-0.0025",router="metis",
                    steps=[dict(**edge,label="Pump.fun Amm",pool=POOL,bps=10000)])
    buy=leg(992,USD,MINT,principal,100000)
    sale=leg(997,MINT,USD,99260+lot_delta,510000)
    screen=dict(mint=MINT,pool=POOL,quote_mint=USD,token_program=PROG,at=1000,dex="pumpswap",
        migration_verified=True,migration_coverage=True,migration_mint=MINT,migration_pool=POOL,
        migration_source="Solana finalized \u00b7 PumpSwap",migration_at=975,reference_only=True,
        entered=False,approved=False,event="skip",roster="flip12-v1",profile="screen74",
        votes=[dict(agent=name,vote="YES" if i<(8 if no else 9) else "NO") for i,name in enumerate(NAMES)],
        vetoes=["MACRO_CHIEF"] if no else [],buy=buy,sale=sale)
    rc={}
    for side in ("buy","sale"):
        q=screen[side]
        rc[side]=dict(side=side,source=URL,venue="pumpswap",mint=MINT,pool=POOL,input_mint=q["input_mint"],
                      output_mint=q["output_mint"],input_raw=q["input_raw"],requested_bps=74,
                      error_free=True,public_only=True,requested_at=q["at"],received_at=q["at"]+1)
    return dict(screen=screen,source=URL,venue="pumpswap",receipts=rc,missing=dict(buy=None,sale=None))

def binding(x):
    s=x["screen"]
    copy={k:s[k] for k in ("mint","pool","quote_mint","token_program","at")}
    return dict(**copy,source_ref=digest(x),source=x["source"],venue=x["venue"],
                buy_at=s["buy"]["at"],sale_at=s["sale"]["at"],
                buy_received_at=x["receipts"]["buy"]["received_at"],
                sale_received_at=x["receipts"]["sale"]["received_at"],
                cash_unit="micro_usdc",lot_unit="token_raw",principal=s["buy"]["input_raw"],
                lot=s["buy"]["minimum_raw"],sale_minimum=s["sale"]["minimum_raw"])

def review(x):
    b=binding(x)
    assert b["sale_minimum"]==506226
    # 620000 all-in and exactly 475000 after non-embedded fees excluding rent.
    fields=dict(principal=b["principal"],rent=110000,sale_minimum=b["sale_minimum"],
                entry_fees=dict(network=10000,priority=0,setup=0,other=0),
                exit_fees=dict(network=21226,priority=0,setup=0,other=0))
    return dict(binding=b,terms=fields,validated_at=1001,expires_at=1045)

def proof(record):
    return wire(record|dict(digest=digest(record)))

def codes(r):
    if isinstance(r,str): return [r]
    if isinstance(r,dict): return codes(list(r.values()))
    return [s for q in r for s in codes(q)]

counts=Counter()
failed=[]
tested=set()
def check(group,name,x,review_data=None,*,at=1002,diagnostic=None,measured=None,matched=None,target=False,reason=None):
    key=(group,name)
    assert key not in tested
    tested.add(key)
    try:
        payload=wire(x) if type(x) is dict else x
        cost=proof(review_data) if type(review_data) is dict else review_data
        saved=deepcopy((payload,cost))
        result=api.verify(payload,at,cost)
        assert (payload,cost)==saved
        assert result["approval_granted"] is False and result["execution_verified"] is False
        assert type(result["forward_trades"]) is int and result["forward_trades"]==0
        if not result["fees_matched"]:
            assert result["totals"] is None
        else:
            terms=json.loads(cost)["terms"]
            def extra(item):
                if type(item) is int:
                    return item
                return 0 if item["included"] else item["micro_usdc"]
            entry=sum(map(extra,terms["entry_fees"].values()))
            leave=sum(map(extra,terms["exit_fees"].values()))
            assert result["totals"]==dict(entry_fee=entry,rent=terms["rent"],
                    debit=500000+entry+terms["rent"],exit_fee=leave,net_minimum=506226-leave)
        why=codes(result["reasons"])
        for field,value in (("diagnostic_eligible",diagnostic),("price_measured",measured),
                            ("fees_matched",matched),("target_pair",target)):
            if value is not None:
                assert result[field] is value,(field,result[field],why)
        if reason:
            assert reason in why,(reason,why)
        if result["price_measured"]:
            decoded=json.loads(payload)
            exact=wire(binding(decoded))
            assert wire(result["binding"])==exact
            assert type(api.export(payload,at)) is bytes and api.export(payload,at)==exact
            # Mutating the returned copy cannot change the retained evidence.
            result["binding"]["principal"]=1
            assert wire(api.verify(payload,at,cost)["binding"])==wire(binding(decoded))
        else:
            assert result["binding"] is None and api.export(payload,at) is None
        counts[group]+=1
    except Exception as exc:
        failed.append((group,name,type(exc).__name__,str(exc)[:240]))

def cases():
    x=fixture()
    z=review(x)
    check("controls","inclusive",x,z,diagnostic=True,measured=True,matched=True,target=True)
    check("controls","no fees",x,diagnostic=True,measured=True,matched=False)
    check("controls","noncanonical whitespace",json.dumps(x,indent=1).encode(),z,
          diagnostic=True,measured=True,matched=True,target=True)
    y=fixture(no=True)
    check("macro","no retains measurement",y,review(y),diagnostic=True,measured=True,matched=True)
    check("macro","old review after vote change",y,z,diagnostic=True,measured=True,matched=False)
    for no in (True,False):
        for side in ("buy","sale","both"):
            y=fixture(no)
            for q in ("buy","sale"):
                if side in (q,"both"):
                    y["screen"][q]=y["receipts"][q]=None
                    y["missing"][q]="timeout" if q=="buy" or side=="sale" else "prior_leg_missing"
            tag="sale_missing_timeout" if side=="sale" else "buy_missing_timeout"
            check("missing",str(no)+side,y,diagnostic=True,measured=False,matched=False,reason=tag)
    for field,val in (("approved",True),("entered",True),("reference_only",False),("migration_verified",False),
                      ("migration_pool",ALT),("vetoes",["MACRO_CHIEF"])):
        y=fixture()
        y["screen"][field]=val
        check("macro",field,y,review(y),diagnostic=False)
    y=fixture()
    y["screen"]["votes"][2]["vote"]="NO"
    y["screen"]["vetoes"]=["RUG_GUARD"]
    check("macro","rug veto",y,review(y),diagnostic=False)
    y=fixture(no=True)
    y["screen"]["vetoes"]=[]
    check("macro","absent veto",y,review(y),diagnostic=False)
    for label,n,lot in (("small",499999,0),("large",500001,0),("short",500000,-1),("excess",500000,1)):
        y=fixture(principal=n,lot_delta=lot)
        check("lot",label,y,review(y),measured=False,matched=False)
    for k,val in (("source",URL+"/"),("source",URL+"?extra"),("venue","raydium"),("fee_status",True)):
        y=fixture()|{k:val}
        check("source",k+repr(val),y,review(y),measured=False)
    for val in ("resolved",True,False,None):
        y=fixture()
        y["screen"]["fee_status"]=val
        check("source","injected "+repr(val),y,review(y),measured=False)
    for side in ("buy","sale"):
        for k,val in (("source",URL+"/"),("venue","other"),("mint",ALT),("pool",ALT),
                      ("input_raw",1),("requested_bps",75),("error_free",1),("public_only",False),
                      ("received_at",1001),("requested_at",900)):
            y=fixture()
            y["receipts"][side][k]=val
            check("receipt",side+k,y,review(y),measured=False,matched=False)
        for k,val in (("expires_at",1002),("mode","ExactOut"),("router","other")):
            y=fixture()
            y["screen"][side][k]=val
            check("receipt",side+k,y,review(y),measured=False)
    y=fixture()
    y["receipts"]["buy"]["received_at"]=998
    check("receipt","sale before arrival",y,review(y),measured=False)

    # Independent validation. Alter one binding field and recompute the review digest.
    for field,val in z["binding"].items():
        y=review(x)
        y["binding"][field]=(float(val) if type(val)==int else val+"x")
        check("join",field,x,y,measured=True,matched=False,reason="join_binding")
    for field in ("principal","lot","sale_minimum","sale_at"):
        y=review(x)
        y["binding"][field]+=1
        check("join",field+" changed",x,y,measured=True,matched=False)
    for field in ("principal","sale_minimum"):
        y=review(x)
        y["terms"][field]+=1
        check("join","terms "+field,x,y,measured=True,matched=False,reason="join_terms")
    for field,value in (("validated_at",999),("validated_at",1003),("expires_at",1002),("expires_at",1001)):
        y=review(x)
        y[field]=value
        check("time",field+str(value),x,y,measured=True,matched=False,reason="join_time")
    for field in ("validated_at","expires_at"):
        y=review(x)
        y[field]=1002 if field=="validated_at" else 1002.001
        check("time","admissible "+field,x,y,measured=True,matched=True,target=True)
    y=fixture()
    y["screen"]["buy"]["expires_at"]=y["screen"]["sale"]["expires_at"]=1100
    for at,ok in ((1052,True),(1052.001,False)):
        check("time","quote age "+str(at),y,review(y)|dict(expires_at=1101),
              at=at,measured=ok,matched=ok,target=ok)
    for when in (True,999,1050,1066):
        check("time","external "+repr(when),x,z,at=when,measured=False)
    for label,side,charge,value in (
        ("overflow rent",None,"rent",110001),("no rent",None,"rent",0),
        ("sale +1","exit_fees","network",21227),("sale -1","exit_fees","network",21225),
        ("entry +1","entry_fees","network",10001),("entry -1","entry_fees","network",9999)):
        y=review(x)
        node=y["terms"][side] if side else y["terms"]
        node[charge]=value
        fits=label in ("no rent","sale -1","entry -1")
        check("limits",label,x,y,measured=True,matched=True,target=fits,
              reason=None if fits else ("entry_with_reserved_rent_over_cap" if not side else "below_95_percent_before_rent"))
    for field in ("entry_fees","exit_fees"):
        for name,value,ok in (
            ("unpriced",dict(units=11,denomination="lamports",micro_usdc=None,included=False),False),
            ("embedded",dict(units=11,denomination="lamports",micro_usdc=None,included=True),True),
            ("currency",dict(units=11,denomination="unknown",micro_usdc=11,included=False),False),
            ("mismatch",dict(units=11,denomination="micro_usdc",micro_usdc=10,included=True),False),
            ("boolean",True,False),("negative",-1,False),("unavailable",None,False),("fraction",0.0,False)):
            y=review(x)
            y["terms"][field]["other"]=value
            check("cost",field+name,x,y,measured=True,matched=ok,target=ok)
    for label,record in (("injected",True),("bare",b"true"),("dict",wire({"fee_status":"resolved"})),
                        ("empty",b""),("mutable",bytearray(proof(z))),
                        ("stale hash",proof(z).replace(b'"rent":110000',b'"rent":0')),
                        ("duplicate",proof(z).replace(b'"rent":110000',b'"rent":0,"rent":110000'))):
        check("review",label,x,record,measured=True,matched=False)
    b=wire(x)
    for label,payload in (
        ("mutable",bytearray(b)),("no bytes",b.decode()),("bad UTF8",b"\xff"),
        ("escaped duplicate",b.replace(b'"input_raw":',b'"input_\\u0072aw":2,"input_raw":',1)),
        ("precision",b.replace(b'"at":992',b'"at":992.00000000000000000001')),
        ("surrogate",b.replace(b'"public_only":true',b'"public_only":"\\udfff"'))):
        check("immutable",label,payload,z,measured=False,matched=False)
    for label in ("unsupported","omission"):
        y=fixture(no=True)
        y["screen"]["sale"]=None
        y["receipts"]["sale"]=None
        y["missing"]["sale"]=None if label=="omission" else "not-a-reason"
        check("missing",label,y,diagnostic=True,measured=False,matched=False,reason="sale_missing_unspecified")
    # A locally computed digest cannot prove independent authorship or truthful charges.
    invented=review(x)
    invented["terms"]["rent"]=0
    for side in ("entry_fees","exit_fees"):
        invented["terms"][side]["network"]=0
    check("limit","self-consistent invented zero fees",x,invented,measured=True,matched=True,target=True)

if __name__=="__main__":
    cases()
    print(json.dumps(dict(passed=sum(counts.values()),total=len(tested),groups=counts,
                          failures=failed,unseen=0),indent=2))
    sys.exit(int(bool(failed)))
