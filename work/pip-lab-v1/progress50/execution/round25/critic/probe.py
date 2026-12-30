"""Adversarial normalized public-record projection. All identifiers are fixture data."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import json,sys
HERE=Path(__file__).resolve().parent
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
sys.path.insert(0,str(HERE.parent))
import validate as v
sys.path.pop(0)

USD="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOL="So11111111111111111111111111111111111111112"
PROG="TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
PROG22="TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
MINT,POOL,AUX,ALT=("1"*31+c for c in "2345")
PUMP="Pump.fun Amm"
NAMES=("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN "
       "TG_SCANNER MIGRATION MACRO_CHIEF POSITION_SIZER SNIPER_EXEC EXIT_MANAGER").split()

def leg(a,b,n,m):
    return dict(input_mint=a,output_mint=b,input_raw=n,output_raw=m)

def step(a,b,n,m,label=PUMP,pool=POOL,weight=10000):
    return dict(**leg(a,b,n,m),label=label,pool=pool,bps=weight)

def fixture(profile="screen74",bridge=False,slip=None,out=100000,ret=510000):
    if slip is None:
        slip=74 if profile=="screen74" else 75
    def make(sale,a,b,n,m):
        low=m-(m*slip//10000)
        steps=[step(a,b,n,m)]
        if bridge:
            steps=([step(a,SOL,n,90000),step(SOL,b,90000,m,"Raydium CP",AUX)] if sale else
                   [step(a,SOL,n,90000,"Raydium CLMM",AUX),step(SOL,b,90000,m)])
        return dict(**leg(a,b,n,m),at=997 if sale else 992,expires_at=1001,mode="ExactIn",
                    minimum_raw=low,slippage_bps=slip,impact_pct="-0.0025",steps=steps,router="metis")
    buy=make(False,USD,MINT,500000,out)
    sale=make(True,MINT,USD,buy["minimum_raw"],ret)
    return dict(mint=MINT,pool=POOL,quote_mint=SOL if bridge else USD,token_program=PROG,
        at=1000,dex="pumpswap",migration_verified=True,migration_coverage=True,migration_mint=MINT,
        migration_pool=POOL,migration_source="Solana finalized \u00b7 PumpSwap",migration_at=955,
        reference_only=True,entered=False,approved=False,event="skip",roster="flip12-v1",
        votes=[dict(agent=name,vote="YES" if i<9 else "NO") for i,name in enumerate(NAMES)],
        vetoes=[],buy=buy,sale=sale,profile=profile,fee_status="resolved")

def encode(x):
    return json.dumps(x,separators=(",",":"),allow_nan=False).encode()

def flat(obj):
    if isinstance(obj,str):
        return [obj]
    if isinstance(obj,dict):
        return flat(list(obj.values()))
    return [r for group in obj for r in flat(group)]

seen=Counter()
counts=Counter()
issues=[]
labels=set()
def check(group,name,x,want=None,market=None,pair=None,target=False,wire=False):
    assert (group,name) not in labels,(group,name)
    labels.add((group,name))
    try:
        supplied=wire or type(x) is bytes
        result=v.verify(x if supplied else encode(x))
        if not supplied:
            assert result==v.assess(deepcopy(x)), "parsed and normalized checks disagree"
        assert result["approval_granted"] is False and result["execution_verified"] is False
        assert type(result["forward_trades"]) is int and result["forward_trades"]==0
        codes=flat(result["reasons"])
        seen.update(codes)
        if want:
            expected = {want} if isinstance(want,str) else set(want)
            assert expected <= set(codes), (sorted(expected-set(codes)),codes)
        assert result["target_pair"] == (result["market_eligible"] and result["pair_consistent"] and not codes)
        if market is not None:
            assert result["market_eligible"] is market,("market",codes)
        if pair is not None:
            assert result["pair_consistent"] is pair,("pair",codes)
        assert result["target_pair"] is target,("target",codes)
        counts[group]+=1
    except Exception as exc:
        issues.append((group,name,type(exc).__name__,str(exc)[:220]))

def cases():
    for name,x in (("direct",fixture()),("bridge",fixture(bridge=True)),("loss",fixture(ret=475000)),
                   ("zero_slip",fixture(slip=0)),("screen75",fixture(slip=75)),
                   ("token22",fixture()|{"token_program":PROG22})):
        check("controls",name,x,market=True,pair=True,target=True)
    check("controls","rehearsal",fixture("rehearsal75"),"rehearsal_only",market=True,pair=True)
    check("controls","market only",fixture()|dict(profile=None,buy=None,sale=None),market=True,pair=False)
    check("controls","unknown fee",fixture()|dict(fee_status="unknown"),"unresolved_fee",market=True,pair=True)
    for k,val,code in (
        ("dex","raydium","migration_venue"),("migration_verified",1,"migration_verified"),
        ("migration_coverage",False,"migration_coverage"),("migration_mint",ALT,"migration_mint"),
        ("migration_pool",ALT,"migration_pool"),("migration_source","other","migration_source"),
        ("migration_at",909.999,"migration_time"),("migration_at",1001,"migration_time"),
        ("at",True,"review_time"),("mint","not a mint","identity_mint"),
        ("pool","bad","identity_pool"),("pool",MINT,"identity_collision"),
        ("approved",True,"reference_status"),("entered",1,"reference_status"),
        ("reference_only",False,"reference_status"),("event","buy","reference_status"),
        ("roster","other","reference_status"),("vetoes",["MIGRATION"],"reference_vetoes")):
        check("market",k+repr(val),fixture()|{k:val},code,market=False)
    for i,vote,code in ((7,"NO","reference_migration_vote"),(9,"YES","reference_declines"),
                        (2,"NO","reference_risk"),(0,"yes","reference_ballots")):
        x=fixture()
        x["votes"][i]["vote"]=vote
        if i==2: x["vetoes"]=["RUG_GUARD"]
        check("market",code,x,code,market=False)
    x=fixture()
    x["votes"][5]=x["votes"][0]
    check("market","duplicate voter",x,"reference_ballots",market=False)
    for field,value in (("quote_mint",ALT),("token_program",ALT)):
        check("identity",field,fixture()|{field:value},market=True,pair=False)
    for q in (499999,500001,True,"500000",500000.0,0,2**64):
        x=fixture()
        x["buy"]["input_raw"]=x["buy"]["steps"][0]["input_raw"]=q
        check("amount","principal "+repr(q),x,"amount_principal" if type(q)is int and 0<q<2**64 else "amount_range",pair=False)
    for n in (99259,99261,100000):
        x=fixture()
        x["sale"]["input_raw"]=x["sale"]["steps"][0]["input_raw"]=n
        check("amount","resale "+str(n),x,"amount_reverse",pair=False)
    for q in ("buy","sale"):
        check("absence",q,fixture()|{q:None},"amount_missing",pair=False)
        for k,val,want in (
            ("at",True,"time"),("at",1000.1,"future"),("at",939.999,"stale"),
            ("expires_at",1000,"expired"),("expires_at",999.99,"expired"),("expires_at",False,"expiry"),
            ("impact_pct","-0.0100001","impact"),("impact_pct",1.0001,"impact"),
            ("impact_pct",True,"impact"),("slippage_bps",76,"slippage"),("slippage_bps",-1,"slippage"),
            ("slippage_bps",74.0,"slippage"),("output_raw",0,"amount"),("minimum_raw",2**64,"threshold"),
            ("steps",[],"steps"),("steps",[None],"step_amount")):
            x=fixture()
            x[q][k]=val
            check("leg",q+k+repr(val),x,q+"_"+want,pair=False)
        for k,val,want in (("mode","ExactOut","amount_mode"),("minimum_raw",700000,"amount_minimum"),
                            ("router","other",None),("input_mint",ALT,q+"_endpoints")):
            x=fixture()
            x[q][k]=val
            check("leg",q+k+repr(val),x,want,pair=False)
        for k,val,want in (("input_raw",1,"balance"),("input_raw",600000,"order"),
                             ("pool",ALT,"candidate"),("pool",MINT,"step_identity"),
                             ("label","Orca","venue_label"),("label","Raydium","candidate"),
                             ("input_mint",ALT,"candidate"),("input_mint",1,"venue_mints"),
                             ("bps",0,"weight"),("bps",9999,"weight_total"),
                             ("output_raw",False,"step_amount")):
            x=fixture()
            x[q]["steps"][0][k]=val
            check("route",q+k+repr(val),x,q+"_"+want,pair=False)

        for change in (-1,1):
            x=fixture()
            x[q]["minimum_raw"]+=change
            if q=="buy":
                x["sale"]["input_raw"]=x["sale"]["steps"][0]["input_raw"]=x[q]["minimum_raw"]
            check("threshold",q+str(change),x,q+"_threshold",pair=False)
        for value in ("-0.01","0.01",-1,1):
            x=fixture()
            x[q]["impact_pct"]=value
            check("threshold",q+repr(value)+"impact",x,pair=True,target=True)
        x=fixture()
        direct=x[q]["steps"][0]
        half=direct|dict(bps=5000,input_raw=direct["input_raw"]//2,output_raw=direct["output_raw"]//2)
        x[q]["steps"]=[half,half.copy()]
        check("split","candidate "+q,x,pair=False)
        for mode in ("split","weight","pool","pump","bad direction","unsupported","missing candidate"):
            x=fixture(bridge=True)
            loc=0 if q=="buy" else 1
            steps=x[q]["steps"]
            hop=steps[loc]
            if mode in ("split","weight"):
                a=hop|dict(bps=5000,input_raw=hop["input_raw"]//2,output_raw=hop["output_raw"]//2)
                other=a|dict(pool=ALT)
                if mode=="weight":
                    a["input_raw"]+=2
                    other["input_raw"]-=2
                steps[loc:loc+1]=[a,other]
            elif mode=="pool":
                hop["pool"]=POOL
            elif mode=="pump":
                hop["label"]=PUMP
            elif mode=="bad direction":
                hop["input_mint"]=MINT
            elif mode=="unsupported":
                hop["label"]="Whirlpool"
            else:
                x[q]["steps"]=[hop]
            check("split",q+mode,x,q+"_weight_amount" if mode=="weight" else None,
                  pair=(mode=="split"),target=(mode=="split"))
        for program in (PROG,PROG22):
            x=fixture()
            x["token_program"]=program
            x[q]["steps"][0]["label"]="Raydium"
            check("identity",q+program,x,q+("_venue_token22" if program==PROG22 else "_candidate"),market=True,pair=False)
    for name,buy,sale,migration,ok,code in (
        ("inclusive",940,952,910,True,None),
        ("spacing",940,952.001,910,False,"quote_spacing"),
        ("backwards",991,990.999,910,False,"sale_before_buy"),
        ("simultaneous",1000,1000,910,True,None),
        ("just over",939.999,951,910,False,"buy_stale")):
        x=fixture()
        x["buy"]["at"],x["sale"]["at"],x["migration_at"]=buy,sale,migration
        check("timing",name,x,code,pair=ok,target=ok)
    for name,profile,out,slip,ok in (
        ("strict atom","screen74",100000,74,False),("subatom","screen74",100001,74,True),
        ("floor minimum","screen74",100001,75,False),("rehearsal floor","rehearsal75",100001,75,False)):
        x=fixture(profile,ret=out,slip=slip)
        x["sale"]["minimum_raw"]-=1
        check("threshold",name,x,None if ok else "sale_threshold",pair=ok,target=ok)
    for i in ("migration_only","unrecognized target","multi"):
        x=fixture()
        x["dex"]="raydium"
        if i!="migration_only":
            for q in ("buy","sale"):
                x[q]["steps"][0]["label"]="Raydium"
        if i=="multi":
            x.update(approved=True,fee_status="unknown")
            x["buy"]["expires_at"]=1000
        want=("migration_venue","reference_status","unresolved_fee","buy_expired","buy_candidate","sale_candidate") if i=="multi" else "migration_venue"
        check("separation",i,x,want,market=False,pair=(i=="migration_only"))
    for field,val in (("profile","screen75"),("fee_status","free"),("unused",True)):
        check("structure",field,fixture()|{field:val})
    for section in (None,"buy","sale","steps","votes"):
        for operation in ("extra","missing"):
            x=fixture()
            d=x["buy"]["steps"][0] if section=="steps" else x["votes"][0] if section=="votes" else x[section] if section else x
            if operation=="extra":
                d["extra"]=True
            else:
                d.pop(next(iter(d)))
            check("structure",operation+str(section),x)
    wire=encode(fixture())
    for name,blob in (
        ("bad bytes",b"\xff"),("object",b"[]"),("trailing",wire+b"true"),
        ("duplicate",b'{"approved":true,'+wire[1:]),
        ("escaped duplicate",wire.replace(b'"input_raw":',b'"input_\\u0072aw":1,"input_raw":',1)),
        ("step duplicate",wire.replace(b'"bps":',b'"bps":200,"bps":',1)),
        ("voter duplicate",wire.replace(b'"vote":',b'"vote":"NO","vote":',1)),
        ("nonfinite",wire.replace(b'"at":992',b'"at":NaN')),
        ("precision",wire.replace(b'"at":997',b'"at":1000.000000000000001'))):
        want=("duplicate_json_field" if "duplicate" in name else "number_precision" if name in ("nonfinite","precision")
              else "record_fields" if name=="object" else "invalid_json")
        check("wire",name,blob,want)
    check("wire","plain text",wire.decode(),"bytes_required",wire=True)
    for val in (USD,SOL):
        x=fixture()|dict(mint=val,migration_mint=val)
        check("identity",val,x,("venue_mint","identity_mint","route_identity"),market=False,pair=False)
    for q in ("buy","sale"):
        x=fixture()
        x[q]["expires_at"]=None
        check("timing",q+"no expiry",x,market=True,pair=True,target=True)
        x=fixture()
        x[q]["steps"][0]["output_raw"]=2**64
        check("amount",q+"step overflow",x,("amount_step_range",q+"_step_amount"),pair=False)
        x=fixture()
        x[q]["steps"][0]["label"]="Raydium"
        x[q]["steps"][0]["pool"]=ALT
        check("route",q+"stand-in",x,q+"_candidate",market=True,pair=False)
    x=fixture()
    x["sale"]["steps"][0]["pool"]=ALT
    x["sale"]["at"]=939
    x["sale"]["expires_at"]=1000
    x["sale"]["input_raw"]+=1
    check("separation","multiple sale failures",x,("sale_candidate","sale_stale","sale_expired","amount_reverse"),market=True,pair=False)

def guard_shapes():
    # These internal guards cannot see non-dictionaries via the production JSON entry point.
    rules={**v.MARKET,**v.PRICE}
    shape=dict(identity="identity_record",migration="migration_record",reference="reference_record",
               path_identity="identity_path",amounts="amount_shape",time="review_time",
               threshold="quote_shape",continuity="route_record",labels="venue_shape")
    for stage,code in shape.items():
        assert code in rules[stage](None), stage
    return len(shape)

if __name__=="__main__":
    cases()
    print(json.dumps(dict(passed=sum(counts.values()),total=len(labels),groups=counts,
                   codes_observed=sorted(seen),helper_checks=guard_shapes(),issues=issues,unseen=0),indent=2))
    sys.exit(int(bool(issues)))
