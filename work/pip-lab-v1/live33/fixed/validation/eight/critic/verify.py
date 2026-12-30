"""In-memory Order timing challenge. No network, reader, application or account imports."""
from __future__ import annotations
import ast
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, localcontext
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace as Box

HERE=Path(__file__).resolve().parent
OPERATOR=HERE.parents[2]/"operator"
MANIFEST="e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"
RELEASE="4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"
DISPATCH="0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9"
FIRST="7d3aa17bd4f3addf92af0a7a8f9cb2f4d403dc0a5b45021bdc66786d77c26590"
REVISED="d8d72c30c76ae25378da577231ee0e64b3054fca248878c66d0446b85238b4c0"
NS=10**9
UTC=1_800_000_000
STEPS=("entry","entry_done","sale","finish","review","publish")


def need(ok,name):
    if not ok:
        raise AssertionError(name)


def pinned(path,digest):
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==digest,path.name)
    return raw


def setup():
    files=json.loads(pinned(OPERATOR/"trial02.json",MANIFEST))
    release=ast.parse(pinned(OPERATOR/"study/release.py",RELEASE))
    e=dict(__name__="__main__",dataclass=dataclass,replace=replace,Decimal=Decimal,
           ROUND_CEILING=ROUND_CEILING,ROUND_DOWN=ROUND_DOWN,localcontext=localcontext,
           math=math,Mapping=Mapping,Fraction=Fraction,re=re,USDC="stable",WSOL="native",
           TOKEN_PROGRAM="legacy",TOKEN_2022="v2",canonical_pump_address=lambda c:c.pair=="pool")
    def pick(source,names):
        if source=="release":
            tree=release
        else:
            path=source+".py"
            tree=ast.parse(pinned(OPERATOR/"trial02"/path,files[path]))
        nodes=[n for n in tree.body if (n.targets[0].id if isinstance(n,ast.Assign)
               and isinstance(n.targets[0],ast.Name) else getattr(n,"name",None)) in names.split()]
        need(len(nodes)==len(names.split()),source)
        exec(compile(ast.Module(nodes,[]),source,"exec"),e)
        return tree
    pick("core/models","Candidate Plan MAX_AGE GAS_USD MAX_SLIPPAGE_PCT SWAP_FEE_PCT")
    pick("core/limits","FIXED BALANCE BUDGET FLOOR MIN_ENTRY MAX_ENTRY Limits _FIXED _CAPITAL "
         "balance_limits limits_for")
    pick("agents/common","number fresh")
    pick("agents/trade","plan_and_limits make_plan")
    pick("agents/risk","rug_issues MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE")
    pick("agents/proof","count recent_sale migration_problem MIGRATION_TTL")
    pick("agents/strength","WARNINGS warning")
    pick("data/route_preview","eligible priced")
    pick("data/reference_rate","_number _integer _stamp _observation _fresh Stamp Proof "
         "PREVIEW_DEX_TTL capture reference_usdc")
    quotes=pick("data/entry_quotes","_SLIP _BATCH_SECONDS")
    pick("release","REFERENCE EIGHT need elapsed is_valid safe_age market amount")
    e["safety"]=Box(fresh=e["fresh"],number=e["number"])
    def predicate(tree,expression):
        found,=[n for n in ast.walk(tree) if isinstance(n,ast.Compare) and ast.unparse(n)==expression]
        return compile(ast.Expression(found),"isolated predicate","eval")
    e["ordinary"]=predicate(quotes,"at <= back_at <= now <= at + 12")
    e["floor"]=predicate(release,"500000 <= self.raw <= 1000000")
    original=ast.parse(pinned(OPERATOR.parent/"routing/control/dispatcher.py",DISPATCH))
    e["dispatch_range"]=predicate(original,"0.5 <= plan.amount <= float(MAX_ENTRY)")
    return e


def stamp(seconds,wall=0,tick=0):
    offset=round(seconds*NS)
    return (UTC*NS+offset+wall,100*NS+offset+tick)


def fixture(e,*,depth=30000.,changes=None,mint_age=0.,price_age=0.):
    c=e["Candidate"]("asset","LAB",.001,UTC-1.,pair="pool",dex_id="pumpswap",quote_mint="stable",
          token_program="legacy",mint_check="verified",mint_decimals=6,contract_safe=True,
          migration_verified=True,migration_at=UTC+2.,migration_mint="asset",migration_pool="pool",
          migration_source="Solana finalized · PumpSwap",audit_at=UTC-5.,creator="creator",
          largest_pct=4.,top10_pct=25.,lp_locked_pct=100.,liquidity_usd=depth,age_minutes=35.,
          mint_disabled=True,freeze_disabled=True,seller_wallets=1,flow_at=UTC-1.,sale_at=UTC-2.,
          macro_at=UTC-5.,volatility_pct=2.,btc_change_pct=0.,sol_change_pct=0.)
    c=replace(c,**(changes or {}))
    mint=e["Stamp"](UTC+1.,stamp(1)[1],0,mint_age)
    price=replace(mint,date_age=price_age)
    p=e["capture"](c,cycle=7,slot=100,block=101,raw_usdc=1,price_clock=price,mint_clock=mint)
    need(p is not None,"artificial proof")
    return c,p


def original(e):
    raw,control,reference=[],[],[]
    for depth in (30000.,60000.):
        c,p=fixture(e,depth=depth)
        native=e["make_plan"](c,e["EIGHT"])
        raw.append(e["amount"](native))
        control.append(eval(e["dispatch_range"],dict(plan=native,MAX_ENTRY=e["MAX_ENTRY"])))
        reference.append(e["amount"](e["make_plan"](c,e["REFERENCE"])))
        need(e["market"](c,UTC+5.) and e["reference_usdc"](c,p,cycle=7,now=UTC+5.,
             tick_ns=stamp(5)[1])==1., "eligible artificial input")
    floor=[eval(e["floor"],dict(self=Box(raw=v))) for v in raw]
    need(raw==[400000,600000] and floor==control==[False,True] and e["_SLIP"]==74
         and reference==[500000,750000],"native sizing")
    stalled=eval(e["ordinary"],dict(at=1000.,back_at=1002.125,now=1002.25))
    slow=eval(e["ordinary"],dict(at=1000.,back_at=1012.,now=1012.025))
    elapsed=e["elapsed"]
    real_stall=elapsed((1000000000,100*NS),(1002250000,112*NS+1))
    real_queue=elapsed((1002125000,100*NS),(1012025000,109900000000))
    need(stalled and not slow and real_stall==12*NS+1 and real_queue==9900000000,
         "two wall-only counterexamples")
    # Rebase the public timestamps, keeping the first nominal sample at UTC+5.
    c,_=fixture(e,changes={"sale_at":UTC-113.5})
    def age(t):
        return e["safe_age"](c,(stamp(2.25)[0]//1000,stamp(2.25)[1]),(t[0]//1000,t[1]))
    need(age(stamp(5)) and not age(stamp(7.125)),"stale in first queue")
    bound=Box(wall=Fraction(1000000001,1000000),tick=1000000001000,budget=Fraction(20))
    need(e["is_valid"](bound,(1000000000,1000000002000)),"pre-bound bin")
    return dict(native_raw=raw,release_raw=reference,release_floor=floor,dispatcher_range=control,
                bps=e["_SLIP"],false_wall_accept_ns=real_stall,
                false_wall_rejection_ns=real_queue,post_wait_stale=True,pre_bound_bin_accepted=True)


def shift(t,axis,delta):
    return tuple(x+(delta if i==axis else 0) for i,x in enumerate(t))


def sequence(entry=5.,sale=7.125,finish=7.625,review=8.,publish=8.25):
    return dict(zip(STEPS,map(stamp,(entry,entry+.625,sale,finish,review,publish)),strict=True))


def exercise(e, bind):
    """Independently specified expected first failure, with no real transport or clock."""
    counts={}
    defects=[]
    terminal=0

    def case(group,name,expected=None,*,times=None,after=None,stop="publish",depth=30000.,
             mutate=None,override=None,**inputs):
        nonlocal terminal
        counts[group]=counts.get(group,0)+1
        ticks=sequence() if times is None else times
        c,p=fixture(e,depth=depth,**inputs)
        reads=[]
        def clock():
            reads.append(step)
            return effective
        checks=Box(market=e["market"],warning=e["warning"],eligible=e["eligible"],priced=e["priced"],
                   reference_usdc=e["reference_usdc"],clear=lambda _:True,clock=clock)
        step="bind"
        effective=stamp(4.)
        fn=bind(c,p,cycle=7,base=stamp(0),anchor=stamp(2.25),stage=stamp(4.),rate=1.,checks=checks)
        if reads:
            defects.append(name+": read at bind")
        failure=None
        if not callable(fn):
            failure="bind"
        else:
            for step in STEPS:
                arg=ticks[step]
                effective=(after or {}).get(step,arg)
                if mutate:
                    mutate(step,checks)
                token,proof=(c,p) if not override else override(step,c,p)
                try:
                    ok=fn(step,token,proof,arg)
                except Exception as exc:
                    failure=step+" raised "+type(exc).__name__
                    break
                if ok is not True:
                    failure=step
                    if ok is not False or fn.stamp is not None:
                        defects.append(name+": nonboolean refusal")
                    if fn(step,c,p,effective) is not False:
                        defects.append(name+": refusal not terminal")
                    terminal+=1
                    break
                if getattr(fn,"stamp",None)!=effective:
                    defects.append(name+": wrong effective stamp "+step)
                if step==stop:
                    break
        if failure!=expected:
            defects.append(f"{name} expected {expected}, got {failure}")

    for depth in (30000.,60000.):
        case("controls",str(depth),depth=depth)
    case("controls","review after batch work",times=sequence(review=25.,publish=27.))
    case("controls","queue before dispatch",times=sequence(entry=7.125,sale=9.25,finish=17.025,
                                                          review=17.25,publish=18.))
    for axis,key in enumerate(("UTC","monotonic")):
        for step in STEPS:
            times=sequence()
            prior=stamp(4.) if step=="entry" else times[STEPS[STEPS.index(step)-1]]
            times[step]=shift(prior,axis,-1)
            case("rollback",key+" before "+step,step,times=times)
            t=sequence()[step]
            case("rollback",key+" during "+step,step,after={step:shift(t,axis,-1)})
        for step,cut,times in [
                ("sale",7.125,sequence()),
                ("finish",17.,sequence(finish=17.,review=18.,publish=19.)),
                ("finish",24.,sequence(14.,16.125,24.,25.,26.)),
                ("review",30.,sequence(review=30.,publish=30.)),
                ("publish",30.,sequence(publish=30.))]:
            for delta in (-1,0,1):
                want=(delta>=0 if cut==7.125 else delta<=0 if cut==17. else delta<0)
                # The other axis is on the passing side of this particular boundary.
                other_delta=0 if cut in (7.125,17.) else -1
                t=shift(shift(stamp(cut),1-axis,other_delta),axis,delta)
                name=f"{key} {step} {cut} {delta}"
                case("cuts",name,None if want else step,times=times|{step:t},stop=step)
                if delta==1 and cut!=7.125:
                    old=shift(t,axis,-2)
                    case("callback",name+" hidden",step,times=times|{step:old},after={step:t},stop=step)

    case("callback","entry callback shifts spacing","sale",after={"entry":stamp(5.125)})
    case("callback","compensated sale",times=sequence(sale=7.25),after={"entry":stamp(5.125)})
    case("callback","first dispatch stale","entry",changes={"sale_at":UTC-114.5},
         after={"entry":stamp(5.625)})
    case("callback","sale callback stale","sale",changes={"macro_at":UTC-592.75},
         after={"sale":stamp(7.375)})
    for step,at in (("entry",5.),("sale",7.125),("publish",8.25)):
        for field,ttl in [("audit_at",600),("sale_at",120),("macro_at",600),("observed_at",90),
                          ("migration_at",90),("mint_age",30),("price_age",60)]:
            values=({field:ttl-(at-1.)} if field.endswith("_age") else
                    {"changes":{field:UTC+at-ttl}})
            case("ages",step+" "+field+" at equality",stop=step,**values)
            for axis in (0,1):
                t=shift(stamp(at),axis,1)
                case("ages",step+" "+field+" +1ns "+str(axis),step,
                     after={step:t},stop=step,**values)
    for change in ({"mint_decimals":7},{"price":.002},{"pair":"other"},{"audit_at":UTC-700.}):
        case("inputs","changed "+next(iter(change)),"sale",
             override=lambda step,c,p:(replace(c,**change) if step=="sale" else c,p))
    case("inputs","different proof","sale",override=lambda step,c,p:(c,replace(p,cycle=8) if step=="sale" else p))
    case("inputs","same-value token copy","sale",override=lambda step,c,p:(replace(c) if step=="sale" else c,p))
    case("inputs","same-value proof copy","sale",override=lambda step,c,p:(c,replace(p) if step=="sale" else p))
    case("inputs","warning after entry","entry_done",mutate=lambda step,c:
         setattr(c,"clear",lambda _:False) if step=="entry_done" else None)
    for k,value in enumerate((None,[],(1,),("1",1),(True,1),(1,False),(0,3),(1,2**64))):
        case("malformed","clock "+str(k),"sale",after={"sale":value})
    case("callback","hidden slow sale crosses pair","sale",
         after={"sale":stamp(17.,tick=1)})
    case("callback","hidden late entry crosses batch","entry",after={"entry":stamp(24.)})
    case("callback","hidden late review crosses cycle","review",after={"review":stamp(30.)})
    def throwing():
        raise RuntimeError("clock unavailable")
    case("malformed","clock exception","finish",mutate=lambda step,c:
         setattr(c,"clock",throwing) if step=="finish" else None)
    return dict(counts=counts,attempts=sum(counts.values()),terminal_probes=terminal,defects=defects)


def guard(path,digest):
    raw=pinned(path,digest)
    ns=dict(__name__="isolated_clock")
    exec(compile(raw,"isolated evidence checks","exec"),ns)
    return ns["bind"]


def drift(e,bind,revised):
    """Simulate elapsed time already spent between base and the earliest header."""
    outcomes={}
    for key,ttl in [("audit_at",600),("macro_at",600),("sale_at",120),("observed_at",90),
                    ("migration_at",90)]:
        out=[]
        for lead in (0,5*NS,5*NS+1,9*NS):
            c,p=fixture(e,changes={key:UTC-ttl+10.})
            p=replace(p,mint_clock=replace(p.mint_clock,tick_ns=stamp(1,tick=lead)[1]),
                      price_clock=replace(p.price_clock,tick_ns=stamp(1,tick=lead)[1]))
            effective=stamp(5,tick=lead)
            checks=Box(market=e["market"],warning=e["warning"],eligible=e["eligible"],
                       priced=e["priced"],reference_usdc=e["reference_usdc"],clear=lambda _:True,
                       clock=lambda:effective)
            f=bind(c,p,cycle=7,base=stamp(0),anchor=stamp(2.25,tick=lead),
                   stage=stamp(4,tick=lead),rate=1.,checks=checks)
            allowed=f("entry",c,p,effective)
            # The evidence was already present before the base. Charge elapsed time from there.
            actual_age=(ttl-10)*NS+max(effective[i]-stamp(0)[i] for i in (0,1))
            need(allowed is ((actual_age<=ttl*NS) if revised else True),key+" drift")
            out.append(allowed)
        outcomes[key]=out
    return outcomes


def jitter(e,bind):
    outcomes=[]
    for lead in (0,1,15625000):
        c,p=fixture(e)
        checks=Box(market=e["market"],warning=e["warning"],eligible=e["eligible"],
                   priced=e["priced"],reference_usdc=e["reference_usdc"],clear=lambda _:True,
                   clock=lambda:current)
        f=bind(c,p,cycle=7,base=stamp(0),anchor=stamp(2.25),stage=stamp(4.),rate=1.,checks=checks)
        times=[stamp(5),stamp(5.625,tick=lead),stamp(7.125),stamp(17)]
        verdicts=[]
        for step,current in zip(STEPS[:4],times,strict=True):
            verdicts.append(f(step,c,p,current))
        by_end=max(b-a for a,b in zip(times[0],times[-1]))
        by_part=sum(max(y-x for x,y in zip(a,b)) for a,b in zip(times,times[1:]))
        need(by_end==12*NS and by_part==by_end+lead and verdicts==[True]*3+[lead==0],
             "intentional segment conservatism")
        outcomes.append(verdicts[-1])
    return outcomes


def verify():
    e=setup()
    first=guard(HERE/"FirstGuard.txt",FIRST)
    revised=guard(HERE/"SecondGuard.txt",REVISED)
    batch=exercise(e,revised)
    need(not batch["defects"],batch["defects"])
    return dict(original=original(e),fixed_guard=batch,first_drift=drift(e,first,False),
                revised_drift=drift(e,revised,True),segment_jitter=jitter(e,revised))


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
