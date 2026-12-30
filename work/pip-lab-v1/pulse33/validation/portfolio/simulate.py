"""One frozen daily TWD mark basket. No future input, clock, transport or writes."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
from statistics import median

HERE=Path(__file__).resolve().parent
START="2026-12-30"
END="2026-12-31"
PLAN="4b0ad8278ab480d1563007091ba323c515a60142716ed455a4a7ff57aada3cda"
PROOF="7376801f2ed8a9c35bb4f99da9fdd2b6f0dead0f37bf6864fee3c038c9ce7dd9"
BASE_SHA="ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe"
SCENARIOS=(10,50)


def need(condition):
    if not condition:
        raise ValueError("Malformed or inconsistent research evidence")


def encoded(data):
    return (json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode("ascii")


def file_hash(path):
    need(path.resolve()==path)
    return sha256(path.read_bytes()).hexdigest()


def evidence():
    reader=HERE.parent/"prospective"/"once.py"
    need(file_hash(HERE/"Plan.md")==PLAN and file_hash(reader)==PROOF)
    state=runpy.run_path(str(reader))
    req,_,base=state["evidence"]("first")
    need(file_hash(HERE.parent/"first"/"rows.jsonl")==BASE_SHA)
    return state,req,base


def display(value, digits=8):
    """Round one exact ratio only at the display boundary."""
    scaled=round(value*10**digits)
    whole, tail=divmod(abs(scaled),10**digits)
    return ("-" if scaled<0 else "")+f"{whole}.{tail:0{digits}d}"


def amount(text):
    return (type(text) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,8})?",text)
            and Fraction(text)>0)


def _reason(row):
    if (row.get("source"),row.get("country"),row.get("venue"),row.get("asof"))!=("twse","TW","XTAI",START):
        return "not_base_listing"
    if row.get("kind")!="common" or not re.fullmatch(r"[1-9][0-9]{3}",row["symbol"]) or row["symbol"].startswith(("91","92")):
        return "outside_common"
    if row.get("currency")!="TWD":
        return "unsupported_currency"
    if row.get("price_kind")!="close" or not amount(row.get("price")):
        return "unpriced"
    if type(row.get("volume")) is not int or not 0<row["volume"]<10**18:
        return "missing_or_zero_volume"
    name=row.get("name")
    if type(name) is not str or not name or not name.isprintable() or name!=name.strip():
        return "name_unclear"
    if "prior" not in row or "prior_asof" not in row or row["prior"] is not None or row["prior_asof"] is not None:
        return "unexpected_prior"
    return None


def universe(rows):
    need(type(rows) is list)
    seen, values, reasons=set(),[],Counter()
    for row in rows:
        need(type(row) is dict and type(row.get("symbol")) is str and row["symbol"] not in seen)
        seen.add(row["symbol"])
        reason=_reason(row)
        if reason:
            reasons[reason]+=1
            continue
        value=Fraction(row["price"])*row["volume"]
        values.append((value,row))
    values.sort(key=lambda x:(-x[0],x[1]["symbol"]))
    need(len(values)>=10 and len({r["name"] for _,r in values[:10]})==10)
    return values,dict(sorted(reasons.items()))


def select(rows):
    ranked,held=universe(rows)
    keys=("symbol","name","country","venue","kind","currency","price","volume")
    picks=[dict({f:r[f] for f in keys},rank=i,weight_pct="10",liquidity_twd=display(v).rstrip("0").rstrip("."))
           for i,(v,r) in enumerate(ranked[:10],1)]
    codes=sorted(r["symbol"] for _,r in ranked)
    return dict(eligible=len(ranked),excluded=held,picks=picks,
                reference_symbols_sha256=sha256(encoded(codes)).hexdigest())


def _stats(ratios):
    need(type(ratios) is list and len(ratios)>0)
    need(all(x is None or type(x) is Fraction and x>0 for x in ratios))
    known=[x for x in ratios if x is not None]
    if not known:
        return 0,None,None
    return len(known),sum(known,Fraction())/len(known),median(known)


def _factor(bps):
    return Fraction(10000-bps,10000+bps)


def pct(x):
    return None if x is None else display((x-1)*100)


def measure(ratios):
    """Each value is an exact target/base mark ratio, or missing."""
    n,mean,mid=_stats(ratios)
    full=n==len(ratios)
    costs={}
    for bps in SCENARIOS:
        factor=_factor(bps)
        costs[str(bps)]=dict(mean_pct=pct(mean*factor) if full else None,
                             median_pct=pct(mid*factor) if full else None)
    return dict(total=len(ratios),observed=n,missing=len(ratios)-n,
                mean_pct=pct(mean) if full else None,median_pct=pct(mid) if full else None,
                paired_mean_pct=pct(mean),paired_median_pct=pct(mid),after_cost=costs)


def compare(basket_ratios,reference_ratios):
    basket=measure(basket_ratios)
    reference=measure(reference_ratios)
    differences=dict(spread_mean_pp=None,spread_median_pp=None)
    if not basket["missing"] and not reference["missing"]:
        _,avg,_=_stats(basket_ratios)
        _,other,mid=_stats(reference_ratios)
        differences.update(spread_mean_pp=display(100*(avg-other)),
                           spread_median_pp=display(100*(avg-mid)))
    return dict(basket=basket,reference=reference,**differences)


def budgets():
    return [{"starting_usd":str(b),"per_name_budget_usd":display(Fraction(b,10),2),
             "flat_mark_friction_usd":{str(k):display(b*(1-_factor(k))) for k in SCENARIOS},
             "fx_rate":None,"shares_bought":None,"realized_usd":None}
            for b in (8,40000)]


def simulate():
    _,request,base=evidence()
    frozen=select(base)
    for item in frozen["picks"]:
        item.update(target_price=None,mark_change_pct=None,reason="awaiting_target")
    return dict(**frozen,source="twse",country="TW",venue="XTAI",currency="TWD",
                baseline_rows=len(base),baseline_sha256=BASE_SHA,plan_sha256=PLAN,
                selection_rule="top_10_close_times_traded_shares",received_utc=request["retrieved_utc"],
                rule_recorded_utc="2026-12-30T17:06:54Z",selection_recorded_utc="2026-12-30T17:07:16Z",
                baseline_day=START,target_day=END,status="pending",status_reason="awaiting_target",
                comparison=compare([None]*10,[None]*frozen["eligible"]),
                hypothetical_bps_per_side=list(SCENARIOS),budgets=budgets(),cash_change_pct="0.00000000",
                reference_basis="equal_weight_including_selected",reference_missing={"awaiting_target":frozen["eligible"]},
                research_only=True,orders=0,simulated_fills=0,verified_pairs=0,live_authority=False,
                investable_return=None,execution_verified=False,action_clearance=False,
                permanent_identity_confirmed=False,denomination="TWD_per_share",
                limitation="Selection came after the baseline close. Neither an entry at that price nor sale proceeds are verified.")


if __name__=="__main__":
    print(encoded(simulate()).decode("ascii"),end="")
