"""Read-only reconciliation. No imports or calls to the integrated pipeline."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
OP = HERE.parents[1] / "operator/native"
PINS = {
    "blind.py":"1c00d3ae0892ff0c099e3cd41fe43e77f6bd2864e288cfd5750efe40d70d6271",
    "Before.md":"a5800da0972e4914ae2e861d7f0b021a1241c62e18af70a949509c7f0f9929af",
    "Outcome.json":"293dfd2ca8912abfff67e25c0472eeed031f1a01f4df56d0519fd87488c1f40d",
    "failed/assumption.py":"6721146e65f222d6af661606bbe19f61ced3a0b13aa66e2cb7432652572eaa32",
    "joined.py":"9e1b37038e870d12643985dd605c9e8b2d9c78d2fce01e862e2bc6cc3dfc26f0",
    "replay.py":"6b31f2ebe566533d621206ef628d0bccbf859de60be07728a94dbff44caeff17"
}


def encoded(x):
    return json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")


def require(actual,expected,label):
    if encoded(actual) != encoded(expected):
        raise ValueError("mismatch at "+label)


def verify():
    for name, digest in PINS.items():
        path = HERE/name if name in ("blind.py","Before.md") else OP/name
        require(sha256(path.read_bytes()).hexdigest(),digest,name)
    blind = run_path(str(HERE/"blind.py"))
    forecast = blind["blind"]()
    before = (OP/"failed/assumption.py").read_text(encoding="utf8")
    corrected = before.replace("need(v['ok']==(name.startswith('unsupported')or name=='excluded_80') and",
        "if name=='excluded_80':need(v['errors']==['excluded_80'],'top_tier')\n"
        "        need(v['ok']==name.startswith('unsupported') and")
    require(corrected,(OP/"joined.py").read_text(encoding="utf8"),"only the top-tier expectation changed")
    data = json.loads((OP/"Outcome.json").read_bytes())
    require({k:v for k,v in data.items() if k not in ("cases","validation","results")},
            dict(scope="offline synthetic only",registration=forecast["source_hashes"]["operator/native/Registered.md"],
                 external_reads=0,authority=False,actual_fees=None,actual_profit=None,market_observations=0,
                 qualifying_sales=0,milestone_credit=0),"authority, registration, no observation")
    matrix = {k:("identity",0) for k in ("reference","other_profile","new_evidence","other_amount",
              "other_size","prior","other_pool","evidence_cycle")}
    matrix.update(floor=("preflight",0),issuer=("warning",0),stale=("guard",0),impact=("reader",1),
                  late=("expired",2),reverse_lot=("reader",2))
    required = [(method,fault) for method in ("Order","Build") for fault in ("clean",*matrix)]
    required.append(("Order","bps"))
    rows = {(row["method"],row["fault"]):row for row in data["cases"]}
    require([len(data["cases"]),sorted(rows)],[31,sorted(required)],"all independent controls")
    reads, reasons = Counter(),Counter()
    for method, fault in required:
        if fault=="clean":
            continue
        outcome, count = ("reported_slippage",2) if fault=="bps" else matrix[fault]
        reported = 75 if fault=="bps" or method=="Build" else 74
        require(rows[method,fault],dict(method=method,fault=fault,authority=False,observed=False,
                outcome=outcome,reads=count,reported_bps=[reported]*count),method+"/"+fault)
        reads[str(count)] += 1
        reasons[outcome] += 1
    require(dict(reads),{"0":22,"1":2,"2":5},"reads before rejection")
    labels = {"excluded_80":"excluded_80","observed_claim":"unverified_observation",
              "relabel_50":"quantity_binding","relabel_75":"quantity_binding",
              "unsupported_40":None,"unsupported_40_build":None}
    require(data["validation"],{k:dict(authority=False,credit=0,observed=False,ok=error is None,
             origin=None if error else "synthetic",errors=[error] if error else [],
             labels=[] if error else ["unsupported_amount"]) for k,error in labels.items()},"size and origin")
    require(sorted(data["results"]),["Build","Order"],"methods")
    prior = json.loads((HERE.parents[1]/"routing/actual/Result.json").read_bytes())
    for name, m in forecast["methods"].items():
        method = name.lower()
        bps = m["requested_bps"][0]
        reference = prior["cases"]["600000_study_"+method+"_none"]
        require(rows[name,"clean"],dict(method=name,fault="clean",authority=False,observed=False,
                    outcome="synthetic_complete",reads=2,reported_bps=m["reported_bps"],requested_bps=bps,
                    amount=m["amount"],cash="7.40",profile="8.00",cycle=17,full_checks=True,
                    valid_at_review=True,templates=reference["templates"],gas=m["reference"]["fee_each"],
                    gates=["entry","entry_done","sale","finish","review","publish"],
                    features=dict(btc_change_pct=0.0,sol_change_pct=0.0,liquidity_usd=51000.0,
                                  volatility_pct=1.0,whale_wallets=None)), name+"/receipt")
        detail=data["results"][name]
        require(detail["size"],dict(allocation_bps=750,amount_raw=600000,reference_raw=750000,gas_micro=20000,
                                    missing=["whale_wallets"],missing_macro=False,scope="arithmetic_only"),name+"/book")
        keys=dict(method=method,bps=bps,coin=1,pool=1,position=1,slot=1)
        pair=dict(**keys,v=1,origin="synthetic",route="guarded",cost="cost_unknown",amount=m["amount"],
                  status="valid_exact_pair",tier_bps=750,reason=None)
        for kind, raw, nominal, minimum in (("entry",m["amount"],m["buy_nominal"],m["buy_min"]),
                                            ("sale",m["sell_in"],m["sell_nominal"],m["sell_min"])):
            leg=dict(**keys,kind=kind,amount=raw)
            pair[kind]=dict(**leg,quote=dict(**leg,nominal=nominal,minimum=minimum))
        require(detail["pair"],pair,name+"/matching nominal, minimum, reverse input and identifiers")
        require(detail["invalid_rows"],["unverified_observation","native_size","native_size","quantity_binding",
                 "row_binding","quote_units",method+"_threshold"],name+"/row checks")
        variants = {"no_new_deposit":"none","one":"one","two":"two_as_negative","unknown":"unproved"}
        require(sorted(detail["projections"]),sorted(variants),name+"/cost cases")
        for scenario, key in variants.items():
            require(detail["projections"][scenario],cost_view(m,forecast["entry_sizing"],key),
                    name+"/cost/"+scenario)
    return dict(sha256=PINS,prediction=blind["PINS"]["Prediction.json"],clean_synthetic_pairs=2,
                negative_cases=sum(reads.values()),negative_reads=dict(reads),negative_reasons=dict(reasons),
                auxiliary_checks=dict(validator_examples=6,mutations_per_method=7,cost_cases_per_method=4),
                actual_fee=None,actual_profit=None,observations=0,progress_credit=0,verified_sales=0,
                live_authority=False,discrepancies=[],timing="Review stages present. Elapsed times not retained.")


def cost_view(m,sizing,key):
    r,n,c = m["reference"],m["network"],m["deposits"][key]
    known=key!="unproved"
    passed=c["opening_ok"] is True
    def gas(source):
        return dict(each_micro_usd=source["fee_each"],need95=source["need95"],
                    need_without_deposit=source["need_to_restore"],risk_ok=source["recovery95"],
                    net_before_setup_micro_usd=str(source["net_before_deposit"]))
    ceiling=dict(cap_ok=c.get("cap80"),entry_micro_usd=c["entry"],fee_each_micro_usd=str(n["fee_each"]),
                 floor_ok=True,locked_micro_usd=c.get("locked"),min_native_lamports=c["min_funding_lamports"],
                 need95=n["need95"],need_cash=c.get("cash_break_even"),need_if_released=n["need_to_restore"],
                 net_before_setup_micro_usd=str(n["net_before_deposit"]),opening_ok=c["opening_ok"],
                 opening_room_lamports=m["max_deposit_for_opening"],restores=c["cash_restored"],
                 risk_ok=n["recovery95"],room_lamports=sizing["max_reserve"])
    model=dict(actual_fee=None,actual_profit=None,actual_rent=None,eligibility=None,live_authority=False,
               verified_trades=0,ceiling=ceiling,reference=dict(**gas(r),calm=True),rounded_plan=gas(n),
               profile=dict(cap_micro_usd=800000,cash_micro_usd=7400000,equity_micro_usd=8000000,min_micro_usd=400000),
               sizing=dict(full_gate=True,preliminary=sizing["full_capacity"],raw=m["amount"] if known else None,
                           refine=True,same=known),status="conditional" if passed else "hold",
               reasons=[] if passed else ["opening_stop"] if known else ["missing_reserve","missing_deposit"],
               later=dict(lot=m["buy_min"],need_if_rates_unchanged_no_new_setup=c["cash_break_even"],
                          observed_sale=None) if passed else None)
    gap=str(-Fraction(c["delta_locked"])) if known else None
    return dict(model=model,unavailable_micro_usd=gap)


if __name__=="__main__":
    receipt=encoded(verify())
    if receipt!=(HERE/"Verification.json").read_bytes():
        raise ValueError("verification changed")
    print("PASS 2 illustrative methods, 29 negatives, 8 cost cases, 0 observations", sha256(receipt).hexdigest())
