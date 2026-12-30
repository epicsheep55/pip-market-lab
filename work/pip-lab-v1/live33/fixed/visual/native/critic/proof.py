"""Read sealed data and recompute the two examples. Do not invoke any planner or dispatcher."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]


def pinned(name,digest):
    raw=(ROOT/name).read_bytes()
    if sha256(raw).hexdigest()!=digest:
        raise ValueError("changed evidence "+name)
    return json.loads(raw) if name.endswith(".json") else raw.decode()


def facts():
    plan=pinned("operator/native/Registered.md","05e1fba582e8b5bde12dfc87ba651f7fa0f3cb67e5ca24f5afb26c7179812c5c")
    routing=pinned("routing/actual/Result.json","074459366c4a5d58456d160cac422c401cf9b869980c441225b5ba89ac5cbc35")
    source=pinned("costs/eight/public/project.py","3dafb55cb041e4d7252948503a7f4b1211d9d330197cac2c3110cbe3817e3adc")
    model=pinned("costs/eight/public/Result.json","b856bdcc99db7234ed4894279c0e9f31d5894a7c2f33347b91a5d5f9289672f0")
    profile=pinned("operator/study/one/Research.json","b3d42a179cbcfc0a405af8da6d061b0c1b8bafde73db5a1c835e2e8682c3314c")["profile"]
    old=pinned("operator/study/one/Observations.json","fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3")
    diag=pinned("operator/study/one/Detail.json","a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f")
    assert profile["reference_only"] and not profile["connected"] and profile["equity"]==profile["cash"]==10
    entries=Counter((a["method"],a["amount"],a["event"]) for c in old["cycles"] for row in c["rows"] if (a:=row["attempt"]))
    assert entries=={("order",500000,"entry_refused"):1,("order",750000,"entry_refused"):3,("build",500000,"entry_refused"):1}
    targets=Counter()
    for row in diag["diagnostics"]:
        if row["reason"]=="assigned":
            observed=old["cycles"][row["position"]-1]["rows"][row["slot"]-1]
            assert observed["slot"]==row["slot"] and observed["attempt"]
            targets[row["target_8"],observed["attempt"]["amount"]]+=1
    assert targets=={(600000,750000):3,(400000,500000):2}
    assert "Frozen before integration" in plan and "$7.40 cash" in plan and "60¢ against 75¢" in plan
    assert "no_public_top_tier_and_fee_exceeds_cap" in source
    assert routing["gates"]["comparison"]["minimum_micro_usdc"]==500000
    assert routing["gates"]["sizes"]["balance8_range"]==[400000,800000]
    assert routing["external_calls"]==routing["gates"]["requests"]==0
    assert model["synthetic"] and not model["live_authority"] and model["actual_pairs"]==model["verified_trades"]==0
    # Amounts below are millionths of a dollar, one USDC at par.
    amount=600000
    target=amount*95//100
    ref=20000
    unit=F(60,1000)
    network=50000*unit
    assert (target,network,target+2*ref,target+2*network)==(570000,3000,610000,576000)
    totals={}
    for method,bps in (("order",74),("build",75)):
        assert routing["cases"][f"400000_study_{method}_none"]["reason"]=="selector"
        assert routing["cases"][f"800000_study_{method}_none"]["reason"]=="cost_cap"
        record=routing["cases"][f"600000_study_{method}_none"]
        assert record["synthetic"] and not record["authority"] and record["status"]=="receipt_only"
        buy=ceil(F(10000-bps,10000)*amount)
        reverse=ceil(F(10000-bps,10000)*buy)
        assert record["inputs"]==[amount,buy] and record["reverse_minimum"]==reverse
        assert [t["bps"] for t in record["templates"]]==[bps,bps]
        assert record["fee_estimate"]==2*ref and record["net_before_rent"]==reverse-2*ref
        assert reverse-2*ref<target<reverse-2*network<amount
        totals[method]=(reverse,reverse-2*ref,int(reverse-2*network))
    cash=tuple(ceil(amount+2*network+i*754475*unit) for i in (0,1,2))
    assert cash==(606000,651269,696537)
    p=model["projections"]
    assert p["public_only"]["ceiling"]["need_cash"] is None
    assert set(p["public_only"]["reasons"])=={"missing_deposit","missing_reserve"}
    for i,k in enumerate(("middle","bridge"),1):
        item=p[k]["ceiling"]
        assert item["need_cash"]==cash[i] and not item["restores"] and item["cap_ok"]
        assert item["opening_ok"]==(i==1) and item["risk_ok"] and not p[k]["reference"]["risk_ok"]
    return totals,cash


if __name__=="__main__":
    print(facts())
