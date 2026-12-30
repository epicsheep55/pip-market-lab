"""Offline Q64.64 interior-only verification of normalized synthetic or released inputs.

No request, provider, signer or production implementation is imported.
The ok flag is an upstream attestation. Normalization cannot prove how a pool,
token program, fixed input-fee mode, authority or vault was authenticated.
"""
from collections import Counter
import json
import sys

Q = 1 << 64
PPM = 1_000_000
CLEARANCE = 100_000_000
U64, U128 = 2**64 - 1, 2**128 - 1
PRINCIPAL = 723_662
ASSETS = ("JUP","RAY","PYTH")
STABLE, WRAPPED = "USDC", "WSOL"
MARKETS = {f"{a}-{q}":(a,q) for a in ASSETS for q in (STABLE,WRAPPED)}
MARKETS["WSOL-USDC"] = (WRAPPED,STABLE)
POOL_FIELDS = set("ok t0 t1 d0 d1 fee tick spacing sqrt liquidity lower upper usable0 usable1".split())
ROW_FIELDS = set("slot clock bank rent pools".split())


class Invalid(ValueError):
    """Malformed record or unsupported schema."""


class Unpriced(ValueError):
    """No valid complete path within the supplied interval and vault support."""


def require(test, reason):
    if not test:
        raise Invalid(reason)


def amount(value, field, lo=0, hi=U64):
    require(type(value) is int and lo <= value <= hi, field)
    return value


def ceil_div(num, den):
    q,r = divmod(num,den)
    return q + int(r != 0)


DECIMALS = {"WSOL":9,"USDC":6,"PYTH":6,"RAY":6,"JUP":6}


def inspect_pool(name, p):
    require(name in MARKETS and type(p) is dict, "pool key or shape")
    require(type(p.get("ok")) is bool, "pool ok")
    if not p["ok"]:
        require(set(p)=={"ok","why"} and type(p["why"]) is str and 0<len(p["why"].strip())<=1024,
                "unavailable pool fields")
        return
    require(set(p)==POOL_FIELDS, "pool fields")
    a,b = p["t0"],p["t1"]
    require(type(a) is str and type(b) is str and {a,b}==set(MARKETS[name]), "asset pair")
    for j,asset in enumerate((a,b)):
        require(amount(p["d"+str(j)],"decimals")==DECIMALS[asset],"scale")
        amount(p["usable"+str(j)],"usable")
    amount(p["fee"],"fee",0,PPM-1)
    amount(p["tick"],"tick",-(2**31),2**31-1)
    amount(p["spacing"],"spacing",1,2**16-1)
    for k in ("lower","upper","sqrt","liquidity"):
        amount(p[k],k,0 if k=="liquidity" else 1,U128)
    require(p["lower"] < p["upper"],"reversed boundaries")


def inside(p, value):
    a,b = p["lower"], p["upper"]
    return a+ceil_div(a,CLEARANCE) < value < b-ceil_div(b,CLEARANCE)


def quote(name,p,source,dest,gross):
    """One step inside a supplied interval, integer atoms in and out."""
    inspect_pool(name,p)
    require((source,dest) in (MARKETS[name], MARKETS[name][::-1]), "wrong path")
    amount(gross,"gross",1)
    if not p["ok"]:
        raise Unpriced(name+":unavailable")
    L,S = p["liquidity"],p["sqrt"]
    if not L:
        raise Unpriced(name+":zero_liquidity")
    if not inside(p,S):
        raise Unpriced(name+":start_clearance")
    net = gross - ceil_div(gross*p["fee"],PPM)
    if net <= 0:
        raise Unpriced(name+":zero_net")
    if source==p["t0"]:
        # Conservative ceil update via the complementary decline.
        drop = net*S*S // (L*Q + net*S)
        E = S-drop
        output = (L*drop) // Q
        vault = p["usable1"]
    else:
        E = S + (net*Q)//L
        output = L*Q*(E-S) // (S*E)
        vault = p["usable0"]
    if not inside(p,E):
        raise Unpriced(name+":end_clearance")
    if E==S or output<=0:
        raise Unpriced(name+":zero_out")
    if output > vault:
        raise Unpriced(name+":vault")
    return {"pool":name,"in":source,"out":dest,"gross":gross,"net":net,
            "start":S,"end":E,"output":output}


def unique_pairs(items):
    d = {}
    for k,v in items:
        require(k not in d,"duplicate key")
        d[k] = v
    return d


def bad_number(_):
    raise Invalid("noninteger")


def int_token(token):
    require(len(token)<=40 and token!="-0","noncanonical integer")
    return int(token)


def parse(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 65536,"reading size")
    return json.loads(raw.decode("utf-8","strict"),parse_int=int_token,
                      parse_float=bad_number,parse_constant=bad_number,
                      object_pairs_hook=unique_pairs)


def check_frame(slot,r):
    require(type(r) is dict and set(r)==ROW_FIELDS and r["slot"]==slot,"frame or slot mismatch")
    for k in ("clock","bank"):
        if r[k] is not None:
            amount(r[k],k,1)
    if r["rent"] is not None:
        require(slot=="1a","unexpected rent")
        amount(r["rent"],"rent")
    require(type(r["pools"]) is dict and set(r["pools"])==set(MARKETS),"market inventory")
    errors = {}
    for name,p in r["pools"].items():
        try:
            inspect_pool(name,p)
        except Invalid as e:
            errors[name] = str(e)
    return errors


def path(asset,via):
    return ([(WRAPPED+"-"+STABLE,STABLE,WRAPPED),(asset+"-"+WRAPPED,WRAPPED,asset)]
            if via else [(asset+"-"+STABLE,STABLE,asset)])


def reverse(legs):
    return [(name,dest,src) for name,src,dest in reversed(legs)]


def unavailable(reason):
    return {"output":None,"reason":reason}


def legset(row,legs,atoms):
    if row["clock"] is None or row["bank"] is None:
        return unavailable("missing_clock_or_bank")
    trace=[]
    for market,src,dst in legs:
        try:
            item=quote(market,row["pools"][market],src,dst,atoms)
        except Unpriced as e:
            return unavailable(str(e))
        except Invalid as e:
            return unavailable(market+":invalid:"+str(e))
        trace.append(item)
        atoms=item["output"]
    return {"output":atoms,"legs":trace}


def timing(a,b):
    if any(r[f] is None for r in (a,b) for f in ("clock","bank")):
        return "missing_clock_or_bank"
    if b["bank"]<=a["bank"]:
        return "bank_not_increasing"
    if not 900<=b["clock"]-a["clock"]<=1140:
        return "lag"
    return None


def path_record(a,b,asset,via):
    route=path(asset,via)
    entry=legset(a,route,PRINCIPAL)
    quantity=entry["output"]
    if quantity is None:
        immediate=unavailable("entry_unpriced")
        later=unavailable("entry_unpriced")
    else:
        immediate=legset(a,reverse(route),quantity)
        reason=timing(a,b)
        later=unavailable(reason) if reason else legset(b,reverse(route),quantity)
    return {"asset":asset,"route":"via" if via else "direct",
            "entry":entry,"immediate":immediate,"timed":later}


def audit(readings):
    names = [str(i)+phase for i in range(1,10) for phase in "ab"]
    require(type(readings) is dict and set(readings)==set(names),"18 planned slots required")
    faults={}
    for slot in names:
        e=check_frame(slot,readings[slot])
        if e:
            faults[slot]=e
    coverage={phase:Counter({"both":0,"direct_only":0,"via_only":0,"neither":0})
              for phase in ("entry","immediate","timed")}
    pairs=[]
    for i in range(1,10):
        a,b=(readings[str(i)+phase] for phase in "ab")
        for asset in ASSETS:
            d,v=(path_record(a,b,asset,via) for via in (False,True))
            diffs={}
            for phase,counts in coverage.items():
                x,y=d[phase]["output"],v[phase]["output"]
                key=("neither" if y is None else "via_only") if x is None else (
                     "direct_only" if y is None else "both")
                counts[key]+=1
                diffs[phase]=y-x if key=="both" else None
                if phase=="immediate":
                    require(all(z is None or 0<z<PRINCIPAL for z in (x,y)),"unchanged-state bound")
            pairs.append({"start":i,"asset":asset,"direct":d,"via":v,
                          "via_minus_direct_atoms":diffs})
    require(len(pairs)==27 and all(sum(c.values())==27 for c in coverage.values()),"denominator")
    return {"faults":faults,"coverage":coverage,"pairs":pairs,
            "principal_micro_usdc":PRINCIPAL,"fees_lamports":2*50000,
            "benchmark_deposit_lamports":767350+754475,"rent_lamports":readings["1a"]["rent"]}


def from_bytes(by_slot):
    """The caller must authenticate each explicitly released reading first."""
    return audit({slot:parse(raw) for slot,raw in by_slot.items()})


def fake_pool(name):
    x,y = MARKETS[name]
    return dict(ok=True,t0=x,t1=y,d0=DECIMALS[x],d1=DECIMALS[y],
                fee=0,tick=0,spacing=64,sqrt=Q,liquidity=Q,
                lower=Q-Q//500,upper=Q+Q//500,usable0=10**12,usable1=10**12)


def fake_slot(i,phase):
    begin=phase=="a"
    return dict(slot=str(i)+phase,clock=1700000000+1200*i+(0 if begin else 1020),
                bank=5000+i*10+(0 if begin else 5),rent=None,
                pools={name:fake_pool(name) for name in MARKETS})


def self_test():
    """Synthetic only. No data files or providers are opened."""
    n=0

    def check(test,why):
        nonlocal n
        require(test,"fixture: "+why)
        n+=1

    def bad(cls,fn,why):
        try:
            fn()
        except cls:
            check(True,why)
            return
        raise Invalid("unexpected acceptance: "+why)

    def look(pool,x=False,g=PRINCIPAL):
        return quote("JUP-USDC",pool,"JUP" if x else STABLE,STABLE if x else "JUP",g)

    p=fake_pool("JUP-USDC")
    tight=dict(p,liquidity=10**14,sqrt=18446762520453625325)
    first=look(tight)
    last=look(tight,True,first["output"])
    check(first["output"]==723660 and last["output"]==723661,"tight interior upper bound")
    check(first["end"]==18446762653945702423 and last["end"]==18446762386961651144,"tight sqrt")

    for src0 in (True,False):
        for fee in (0,1,2500,3000):
            for S in (Q-Q//1000000,Q,Q+Q//1000000):
                for L in (10**14,Q,3*Q//2):
                    r=dict(p,liquidity=L,fee=fee,sqrt=S)
                    x=look(r,src0)
                    out=x["output"]
                    net=(PPM-fee)*PRINCIPAL//PPM
                    check(x["net"]==net,"fee")
                    E=x["end"]
                    if src0:
                        num=L*Q*S
                        den=L*Q+net*S
                        check((E-1)*den<num<=E*den,"ceil")
                        check(out*Q<=L*(S-E)<(out+1)*Q,"token1 floor")
                        check(out*Q*Q<net*S*S,"strict token1")
                    else:
                        check((E-S)*L<=net*Q<(E-S+1)*L,"floor")
                        check(out*S*E<=L*Q*(E-S)<(out+1)*S*E,"token0 floor")
                        check(out*S*S<net*Q*Q,"strict token0")
                    check(0<look(r,not src0,out)["output"]<PRINCIPAL,"unchanged reverse")
    for boundary,direction in ((p["lower"],1),(p["upper"],-1)):
        edge=boundary+direction*ceil_div(boundary,CLEARANCE)
        check(not inside(p,edge) and inside(p,edge+direction),"strict clearance")
        bad(Unpriced,lambda:look(dict(p,sqrt=edge)),"edge")
        check(inside(p,edge+direction),"inner unit")
        bad(Unpriced,lambda:look(dict(p,sqrt=edge+direction),direction==1),"end clearance")
    for x in (True,False):
        k="usable1" if x else "usable0"
        y=look(p,x)["output"]
        check(look(dict(p,**{k:y}),x)["output"]==y,"usable equality")
        bad(Unpriced,lambda:look(dict(p,**{k:y-1}),x),"short vault")

    for raw in (b'{"i":1,"i":2}',b'{"i":1,"\\u0069":3}',b'1e5',b'1.0',b'-0',b'NaN'):
        bad(Invalid,lambda:parse(raw),"numeric or duplicate JSON")
    for k,v in (("liquidity",True),("sqrt",U128+1),("fee",PPM),("t0","USDC"),
                ("d0",9),("usable0",-1),("tick",False),("ok",1),("spacing",0)):
        bad(Invalid,lambda:look(dict(p,**{k:v})),"invalid "+k)
    bad(Unpriced,lambda:look(dict(p,liquidity=0)),"zero L")
    bad(Unpriced,lambda:look(dict(p,fee=PPM-1)),"no net")
    bad(Unpriced,lambda:look(p,False,1),"zero output")
    slots=[fake_slot(i,z) for i in range(1,10) for z in "ab"]
    reading={r["slot"]:r for r in slots}
    packet={k:json.dumps(v).encode() for k,v in reading.items()}
    report=from_bytes(packet)
    for phase,c in report["coverage"].items():
        check(c["both"]==27,"full "+phase)
    rows=report["pairs"]
    check(all(d["direct"]["immediate"]["output"]==723660 for d in rows),"full direct")
    check(all(d["via"]["immediate"]["output"]==723658 for d in rows),"full via")
    check(report==audit(reading),"determinism")
    check(packet=={k:json.dumps(v).encode() for k,v in reading.items()},"immutable input")
    a,b=slots[:2]
    check(path_record(a,b,"JUP",True)==rows[0]["via"],"via again")
    for seconds,ok in ((899,False),(900,True),(1140,True),(1141,False)):
        check((timing(a,dict(b,clock=a["clock"]+seconds)) is None)==ok,"lag")

    check(timing(a,dict(b,bank=a["bank"]))=="bank_not_increasing","same bank")
    check(timing(a,dict(b,bank=None))=="missing_clock_or_bank","null bank")
    bad(Invalid,lambda:check_frame("1b",dict(b,rent=0)),"rent placement")
    bad(Invalid,lambda:check_frame("1a",b),"wrong key")
    a["pools"]["JUP-USDC"]["usable1"]=1
    one=path_record(a,b,"JUP",False)
    check(one["immediate"]["output"] is None and one["timed"]["output"]==723660,
          "independent reversal")
    a["pools"]["JUP-USDC"]=fake_pool("JUP-USDC")
    b["pools"]["WSOL-USDC"]={"ok":False,"why":"unavailable"}
    reading["2a"]["pools"]["RAY-USDC"]={"ok":False,"why":"unavailable"}
    reading["3b"]["bank"]=reading["3a"]["bank"]
    sparse=audit(reading)
    check(sparse["coverage"]["timed"]=={"both":20,"direct_only":3,"via_only":1,"neither":3},
          "missing bridge and one bad lag pair")
    check(sparse["coverage"]["entry"]["both"]==26,"sparse entry")
    check(sparse["coverage"]["immediate"]["both"]==26,"sparse immediate")
    return {"mode":"synthetic","checks":n,"upper_bound_attained":last["output"],
            "sparse_timed":sparse["coverage"]["timed"]}


if __name__=="__main__":
    require(sys.argv[1:]==["--self-test"],"self-test only. Use from_bytes for verified packets")
    print(json.dumps(self_test(),sort_keys=True))
