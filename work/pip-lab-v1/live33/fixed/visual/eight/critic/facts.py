"""Reconcile the closed $8 examples in whole micro-units. No model, application or data imports."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
HASHES={
    "ideas/eight/lead/Result.json":"0eb588894d1e931b593b71b3873a391cf76a2ef4c8556be2dbf0c3c6626b1830",
    "ideas/next/lead/Binding.json":"26cea65288d4206870928e4f1ce54de1296955ac848f06451758c382e1a3ab1d",
    "evidence50/Result.json":"41d3942d5f5dee8116e27c774b77098f1b92bcead8237c484280ecd2dfd4a485",
    "evidence50/eight/Study.json":"453df44ec5a579859463daea19cbe0c5f34ce1a1a265fb0b1a7075ddd29e8f59",
    "../field/dataset/Receipt.json":"3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"
}

def require(ok,why):
    if not ok:
        raise ValueError(why)


def read(rel):
    raw=(ROOT/rel).read_bytes()
    require(sha256(raw).hexdigest()==HASHES[rel],"changed evidence "+rel)
    return json.loads(raw)


def facts():
    plan=read("ideas/eight/lead/Result.json")
    match=read("ideas/next/lead/Binding.json")
    receipt=read("evidence50/Result.json")
    proposal=read("evidence50/eight/Study.json")
    window=read("../field/dataset/Receipt.json")
    require(proposal["state"]=="unregistered" and proposal["start_utc"] is None,"study status")
    opening=proposal["opening"]
    require(opening["initial_cash_micro_usd"]==opening["initial_equity_micro_usd"]==8000000 and
            opening["allow_reference_data"] is False,"separate $8 pilot")
    require(window["cycles"]==list(range(17738,17750)) and not window["discrepancies"],"watch-only series")
    totals=window["totals"]
    require(totals["requested"]==totals["failed"]==9 and totals["skipped"]==22 and
            totals["candidates"]==totals["reference"]==31 and totals["entered"]==totals["complete"]==0,"baseline")
    require(plan["synthetic"] is True and receipt["artificial"] is True,"source type")
    require(plan["usdc_usd"]=="1" and plan["entry_cap_micro"]==620000,"basis")
    study=receipt["entry_raw"]
    require(study==match["quote_raw"]==500000,"original input")
    amounts=[]
    for scenario,bps in (("base",500),("middle",750),("upper",1000)):
        plans=plan["cases"][scenario]["plans"]
        balance=plans["balance_no_pause/eight"]
        reference=plans["balance_no_pause/reference"]
        fixed=plans["fixed/eight"]
        require((balance["equity_micro"],balance["cash_micro"])==(8000000,7400000),"synthetic profile")
        require(reference["equity_micro"]==reference["cash_micro"]==10000000,"reference substitution")
        require(fixed["equity_micro"]<fixed["floor_micro"]==8500000 and fixed["floor_ok"] is False,"fixed profile floor")
        require(not balance["estimated_round_trip_ok"],"planning estimate")
        for item in (balance,reference):
            tier=item["equity_micro"]*bps//10000
            require(item["amount_raw"]==min(tier,800000),"actual plan tier")
        amounts.append((balance["amount_raw"],reference["amount_raw"]))
    require(amounts==[(400000,500000),(600000,750000),(800000,800000)],"tiers")
    require(Decimal(match["planned_size"])*1000000==amounts[0][0]!=study,"size mismatch")
    require(match["size_match"] is False and match["quote_problem"]=="Quoted size changed","binding outcome")
    require(match["eligible_entries"]==match["eligible_sales"]==match["market_credit"]==0,"unsupported activity")
    require(receipt["market"]==[1,4] and receipt["fresh_sales"]==[0,100],"official measures")
    require(receipt["requested_bps"]=={"order":74,"build":75},"different evidence rules")
    require(not receipt["live_authority"] and receipt["credit_added"]==receipt["verified_trades"]==0,"authority")
    require(receipt["baseline"]["pairs"]==0 and receipt["observed_provider_pairs"]==0,"observed pairs")
    example=receipt["build_same_price_at_par"][0]
    require(example["fee_each"]==20000,"allowances")
    recovery=example["need95"]-2*example["fee_each"]
    require(recovery==study*95//100==475000 and study-recovery==25000,"95% does not restore principal")
    require(example["restore"]==study+2*example["fee_each"]==540000,"break-even floor before setup")
    return dict(balance=[a for a,_ in amounts],reference=[b for _,b in amounts],
                study=study,recovery=recovery,shortfall=study-recovery)


if __name__=="__main__":
    print(facts())
