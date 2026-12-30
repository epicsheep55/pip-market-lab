"""Independent synthetic mixed controls. Never share a mutable fixture between cases."""
from copy import deepcopy
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path
import runpy
import sys

s=runpy.run_path(str(Path(__file__).resolve().parents[1]/"seed.py"))

def cases():
    def emit(tag,kind,note):
        out=deepcopy(row)
        out.update(id="crit_"+tag,kind=kind,expect="keep" if kind=="consistent" else "hold",reason=note)
        return out

    # Reuse the same mutable builder, but freeze an independent record for each call.
    row=s["seed"]("unused","keep","consistent","mutable builder",split=True)
    buy,sale=row["buy"],row["sale"]
    b0,b1,_=buy["routePlan"]
    _,s0,s1=sale["routePlan"]
    for leg in (buy,sale):
        leg["priceImpactPct"]="0.00250001"   # exactly one millionth of a percentage point apart
        for step in leg["routePlan"]:
            step["percent"]=D(step["bps"])/100
            step["candidateSwaps"]=[]
    yield emit("01_split","consistent","Exact tolerance and balanced split on two distinct bridge keys.")
    s0["swapInfo"]["label"]="Raydium CP"
    yield emit("02_drift","contradiction","Only one side changes the label of the same bridge key.")
    b0["swapInfo"]["label"]="Raydium CP"
    yield emit("03_fresh","consistent","Fresh pair binds both sides to CP after a conflicting pair.")
    b1["percent"]=D("49.999999999999999999999")
    yield emit("04_rounded","ambiguous","A fractional hint differs from exact bps despite float rounding.")
    b1["percent"]=50.0
    s1["candidateSwaps"]=[{"other":1}]
    yield emit("05_original","original_hold","Exact weights cannot override the original substitute-swap rejection.")
    s1["candidateSwaps"]=None
    yield emit("06_clean","consistent","Earlier rejection must not alter a clean pair using the same keys.")

    row=s["seed"]("unused","keep","consistent","independent impact and fee tests",direct=True)
    buy,sale=row["buy"],row["sale"]
    buy.update(priceImpact=D("0.0000004"),priceImpactPct="-0.000000004")
    sale.update(priceImpact=D("-0.9999994"),priceImpactPct="-0.01")
    yield emit("07_sign","contradiction","Opposite nonzero signs disagree even within tolerance.")
    buy["priceImpact"]=0
    yield emit("08_zero","consistent","Zero has no opposite sign. Both values are safely below the cap.")
    sale["priceImpactPct"]="-0.010000003"
    yield emit("09_cap","contradiction","Sub-tolerance difference crosses the negative impact cap.")
    sale["priceImpactPct"]="-0.01"
    buy["priceImpactPct"]=None
    yield emit("10_null","consistent","Null legacy field leaves the numeric field in charge.")
    buy["priceImpact"]=None
    buy["priceImpactPct"]="0"
    yield emit("11_bad_primary","original_hold","A present null primary cannot fall back to valid legacy text.")

    row=s["seed"]("unused","keep","consistent","gross sale with explicit output charge")
    sale=row["sale"]
    sale.update(outAmount="891000",otherAmountThreshold="884406",feeBps=100,feeMint=s["U"])
    fee=sale["platformFee"]=dict(feeBps=100,feeMint=s["U"],amount="9000")
    sale.update(priceImpact=D("-0.0000004"),priceImpactPct="0")
    yield emit("12_fee","consistent","One percent of 900000 debited in the output units, with tiny impact.")
    sale["feeMint"]=fee["feeMint"]=s["T"]
    yield emit("13_units","ambiguous","Matching integer names input units but only output was reduced.")
    sale["feeMint"]=fee["feeMint"]=s["U"]
    fee["amount"]="9001"
    yield emit("14_charge","contradiction","One extra unit declared in the correct output denomination.")
    fee["amount"]="9000"
    sale["priceImpactPct"]="0.000000004"
    yield emit("15_other","contradiction","A consistent fee cannot excuse opposite impact signs.")
    sale["priceImpactPct"]="0"
    yield emit("16_restored","consistent","Reset the builder to a consistent fee and a neutral comparison.")

    row=s["seed"]("unused","keep","consistent","one-unit fee boundary",quantity=10000,direct=True)
    buy=row["buy"]
    buy.update(feeBps=1,feeMint=s["U"],platformFee=dict(feeBps=1,feeMint=s["U"],amount=1))
    buy["routePlan"][0]["swapInfo"]["inAmount"]="9999"
    yield emit("17_single","consistent","One unit removed from the input at one basis point.")
    buy["platformFee"]["amount"]=True
    yield emit("18_bool","malformed","Boolean true compares equal to one but cannot document an amount.")
    buy["platformFee"]["amount"]="1"
    yield emit("19_text","consistent","An integer digit string documents the same one-unit reduction.")

def check_generation():
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
    assert __debug__ and sys.dont_write_bytecode
    rows=list(cases())
    assert rows==list(cases()) and len(rows)==len({r["id"] for r in rows})==19
    assert all(r["prior_buy"] is None and r["prior_sale"] is None for r in rows)
    for row in rows:
        assert row["buy"]["otherAmountThreshold"]==row["sale"]["inAmount"]
        for leg in (row["buy"],row["sale"]):
            out=int(leg["outAmount"])
            floor=int(leg["otherAmountThreshold"])
            assert abs(F(out*9926,10000)-floor)<1 and floor*10000>=9925*out
    assert sum(r["expect"]=="keep" for r in rows)==9
    assert abs(F("0.25")-100*F("0.00250001"))==F(1,1000000)
    assert abs(F("-0.9999994")-100*F("-0.010000003"))<F(1,1000000)
    assert F("0.9999994")<=1<100*F("0.010000003")
    assert F("0.0000004")+100*F("0.000000004")<F(1,1000000)
    assert 900000*100//10000==9000==900000-891000
    assert 10000//10000==1==10000-9999
    for i,row in enumerate(rows):
        row["buy"]["routePlan"][0]["swapInfo"]["label"]="changed"
        row["sale"]["routePlan"][0]["swapInfo"]["inAmount"]="0"
        assert rows[i+1:]==list(cases())[i+1:]
    print("19 distinct cases, 9 expected keeps and 10 expected holds. Independent copies verified.")

if __name__=="__main__":
    check_generation()
