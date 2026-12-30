"""PIP-622. Read one closed anonymous record. No app imports, I/O beyond designated files or transport."""
import ast
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import re
import sys
from types import SimpleNamespace


HERE=Path(__file__).resolve().parent
STUDY=HERE.parents[1]/"operator/fifty/one/Observations.json"
TRIAL=HERE.parents[2]/"live33/fixed/operator/trial03"
PINS={
    "observation":"09934bbca71571486542752bf166bf14dd208a08b7b4f9242036c2dc28894595",
    "data/entry_quotes.py":"08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107",
    "agents/common.py":"5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "core/models.py":"b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "live/admission.py":"c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
}


def require(ok):
    if not ok:
        raise ValueError("closed observation or numerical check changed")


def source(key):
    blob=(STUDY if key=="observation" else TRIAL/key).read_bytes()
    require(sha256(blob).hexdigest()==PINS[key])
    return blob


def numeric_functions():
    env=dict(D=Decimal,Decimal=Decimal,localcontext=localcontext,Intent=object,Blocked=ValueError,
             re=re,Unavailable=ValueError)
    for name,functions in [("agents/common.py",{"number"}),("live/admission.py",{"require","validate_route_price"}),
                           ("core/models.py",set()),("data/entry_quotes.py",{"_impact"})]:
        tree=ast.parse(source(name))
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in functions]
        require(len(nodes)==len(functions))
        for n in tree.body:
            if isinstance(n,ast.Assign) and getattr(n.targets[0],"id","") in ("_SLIP","MAX_SLIPPAGE_PCT"):
                env[n.targets[0].id]=ast.literal_eval(n.value)
        exec(compile(ast.Module(nodes,[]),name,"exec"),env)
    refusal,=[n for n in ast.walk(tree) if isinstance(n,ast.If) and n.lineno==406]
    expr=compile(ast.Expression(refusal.test),"quantity predicate","eval")
    def threshold(out,minimum,bps):
        return not eval(expr,{"out":out,"minimum":minimum,"bps":bps})
    require(env["_SLIP"]==74 and env["MAX_SLIPPAGE_PCT"]==1)
    return env["validate_route_price"],env["_impact"],threshold


def fixed(value,places=12):
    with localcontext(prec=72):
        return format(Decimal(value.numerator)/Decimal(value.denominator),f".{places}f")


def one(rows,slot):
    row,=[r for r in rows if r["slot"]==slot]
    return row


def run():
    guard,impact,threshold=numeric_functions()
    data=json.loads(source("observation"))
    c=data["cycle"]
    require(data["synthetic"] is False and data["unfunded"] is True and data["orders"]==0)
    require(data["halt"]=="partial_sources" and data["discovery"][0]["health"]["state"]=="partial")
    slot,=c["assigned_slots"]
    r=one(c["rows"],slot)
    d=one(data["details"],slot)
    diag=one(data["diagnostics"],slot)
    vote=one(data["full_ballots"],slot)
    require(slot==3 and r["preflight"] and r["started"] and
            r["attempt"]==dict(amount=500000,bps=74,event="entry_refused",method="order",reason="price_band"))
    require(vote["asset"]==r["coin"] and vote["pool"]==r["pool"] and vote["vetoes"]==["MACRO_CHIEF"]
            and vote["checked"]==dict(amount=500000,macro=False,migration=True,rug=True,yes=2))
    require(vote["leg_verified"] is False and vote["approved"] is False and d["reviewed_legs"]=={} and
            d["measures"] is None and d["fresh_all"] is False and d["sale_bps"] is None)
    request,=[q for q in data["requests"] if q["kind"] in ("entry","sale")]
    require(request["slot"]==slot and request["kind"]=="entry" and request["status"]==200 and
            request["method"]=="order" and request["bps"]==d["entry_bps"]==diag["bps"]==74)
    require(d["dispatches"]==data["counts"]["entry"]==1 and data["counts"].get("sale",0)==0)
    require(list(d["amounts"])==["entry"] and d["impact_unit"]=="unsigned percentage points")
    raw,nominal,minimum=d["amounts"]["entry"]
    require(all(type(z) is int and 0<z<2**64 for z in (raw,nominal,minimum)))
    require(raw==request["amount"]==diag["target_10"]==vote["amount"]==r["amount"]==500000)
    require(d["entry_minimum"]==minimum and diag["target_8"]==vote["size_eight"]==400000
            and vote["reference_budget_micro"]==10000000 and d["decimals"]==6)
    sent,tick=d["handshakes"]["entry"]
    done,tick_done=d["handshakes"]["entry_done"]
    require(sent==request["send_wall_ns"] and tick==request["send_ns"] and sent<=done and tick<=tick_done)
    when=datetime.fromtimestamp(sent//10**9,UTC).strftime("%Y-%m-%dT%H:%M:%S")+f".{sent%10**9:09d}Z"

    # Exact check uses integer ratios of the saved decimal texts, not the parsed floats.
    price,rate,measured=(F(d["price"]),F(d["usdc_usd"]),F(d["impact"]["entry"]))
    require(0<price and F(".995")<=rate<=F("1.005") and 0<=measured<=1)
    probe=Decimal(d["impact"]["entry"])
    require(impact({"priceImpact":probe})==impact({"priceImpact":probe.copy_negate()})==float(probe))
    value=F(raw,10**6)*rate
    reference=value*10**d["decimals"]/price
    lower,upper=reference*F(".97"),reference*F("1.03")
    first,last=ceil(lower),floor(upper)
    require(minimum<nominal<first<=last)
    require(first==1515574790 and last==1609321683 and first-minimum==81282987)
    gap=10000*minimum-9926*nominal
    require(gap==-2940 and abs(gap)<10000 and 9925*nominal<=10000*minimum<=10000*nominal)
    require(threshold(nominal,minimum,74))
    spot=float(d["price"])
    original_rate=float(d["usdc_usd"])
    require(F(str(spot))==price and F(str(original_rate))==rate)
    def allowed(n,m,u=original_rate):
        try:
            guard(SimpleNamespace(raw=raw,buy=True,price=spot),d["decimals"],m,n,spot,usdc=u)
            return True
        except ValueError as err:
            require("outside the 3% limit" in str(err))
            return False
    require(not allowed(nominal,minimum) and not allowed(nominal,nominal))
    require(not allowed(nominal,minimum,.995) and not allowed(nominal,minimum,1.005))
    # Analytical extremes. Even a nominal-sized minimum at the original quote cannot pass.
    low_rate_floor=ceil(F(raw*995,1000)*F(97,100)*10**d["decimals"]/10**6/price)
    max_rate=minimum*price*10**6*100/(raw*97*10**d["decimals"])
    require(max_rate<F(".995") and low_rate_floor>nominal)
    # Counterfactual sensitivity at the frozen price. These are not observed lots.
    least=(first-1)*10000//9926+1
    cases=[]
    for n in (least-1,least,least+1):
        for m in (floor(F(n*9926,10000)),ceil(F(n*9926,10000))):
            require(threshold(n,m,74) and allowed(n,m)==(first<=m<=n<=last))
            cases.append(dict(nominal=n,minimum=m,price_only=allowed(n,m)))
    require([a["price_only"] for a in cases]==[False,False,False,True,True,True])
    return dict(pins=PINS,check_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                source_status="partial_sources",slot=slot,requested_utc=when,
                route_starts=1,reverse_starts=0,requested_and_reported_bps=74,
                reference_budget_usd=10,reference_input_micro_usdc=raw,separate_eight_label_micro_usdc=400000,
                spot_usd=d["price"],usd_per_usdc=d["usdc_usd"],token_decimals=d["decimals"],
                raw_nominal=nominal,raw_minimum=minimum,raw_fair=fixed(reference),
                minimum_required=first,nominal_ceiling=last,raw_shortfall=first-minimum,
                nominal_change_vs_fair_pct=fixed(100*(nominal/reference-1)),
                minimum_change_vs_fair_pct=fixed(100*(minimum/reference-1)),
                minimum_marked_usd=fixed(price*minimum/10**d["decimals"],14),
                required_minimum_marked_usd=fixed(value*F(".97"),20),
                nominal_below_upper_bound=True,minimum_above_or_equal_lower_bound=False,
                stated_minimum_minus_proportional_raw=fixed(F(gap,10000),4),
                reported_threshold_ok=True,impact_unsigned_pct=d["impact"]["entry"],
                impact_sign=None,impact_magnitude_ok=True,reproduced_price_refusal=True,
                smallest_required_at_allowed_rates=low_rate_floor,maximum_conversion_for_current_minimum=fixed(max_rate),
                synthetic_numeric_edges=cases,original_verified_legs=0,macro_veto=True,verified_sales=0,
                actual_charges=None,net_return=None,new_reads=0,trade_authority=False)


if __name__=="__main__":
    require(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    require(sys.argv[1:] in ([],["save"]))
    b=(json.dumps(run(),indent=2,sort_keys=True)+"\n").encode()
    target=HERE/"Result.json"
    if sys.argv[1:]==["save"]:
        with target.open("xb") as f:
            f.write(b)
    require(target.read_bytes()==b)
    print("PIP-622 price refusal checked",sha256(b).hexdigest())
