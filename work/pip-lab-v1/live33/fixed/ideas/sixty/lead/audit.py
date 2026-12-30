"""Audit only the original nominal size and preassigned method. No pricing or requests."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
PLAN=HERE.parents[2]/"operator/sixty/Plan.md"
CHECKER=HERE.parents[1]/"eight/native/lead/sizing.py"
if sha256(PLAN.read_bytes()).hexdigest()!="700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860":
    raise RuntimeError("Changed study plan")
if sha256(CHECKER.read_bytes()).hexdigest()!="3b539b693e546dafa268e65afb8b5cff4146f1bea934eda96fa316f5f40e0838":
    raise RuntimeError("Changed native verifier")
native=run_path(str(CHECKER))["verify"]


def require(value, code):
    if not value:
        raise ValueError(code)


def fields(x,*names):
    require(type(x) is dict and set(names)<=x.keys(),"required fields")


def integer(v, lo, hi):
    require(type(v) is int and lo<=v<=hi,"typed integer")


def _index(data):
    table={}
    require(type(data) is list,"diagnostics list")
    for d in data:
        fields(d,"position","slot")
        integer(d["position"],1,12)
        integer(d["slot"],1,3)
        key=d["position"], d["slot"]
        require(key not in table,"duplicate diagnostics")
        table[key]=d
    return table


def _classify(features, computation):
    if computation["missing_macro"]:
        return "macro_unavailable"
    if computation["gas_micro"]!=20000:
        return "outside_calm"
    if features["liquidity_usd"] is None:
        return "depth_unavailable"
    if features["liquidity_usd"]<50000:
        return "depth_below_cut"
    return "native_60"


def _assess(row,d,first):
    fields(d,"features","target_8","target_10","gas_micro","reason","method","bps")
    for name in ("coin","pool"):
        if name in d:
            require(type(d[name]) is int and d[name]==row[name],"diagnostic identity")
    reason=d["reason"]
    require(type(reason) is str and bool(reason),"reason")
    require((reason=="repeat")== (not first),"reused identity")
    result=native(d["features"], amount_raw=d["target_8"],
                  reference_raw=d["target_10"],gas_micro=d["gas_micro"])
    require(d["features"]["whale_wallets"] is None,"buyer proof outside reduced input")
    require(type(row["amount"]) is int and row["amount"]==result["amount_raw"],"changed original size")
    category=_classify(d["features"],result)
    intent=reason=="assigned"
    require(row["preflight"] is None or type(row["preflight"]) is bool,"preflight type")
    require((row["preflight"] is True)==intent,"assignment conflict")
    attempt=row["attempt"]
    if intent:
        require(first and category=="native_60","ineligible assignment")
        require(d["method"]=="order" and type(d["bps"]) is int and d["bps"]==74,"assignment method")
        require((row["amount"],d["target_10"],d["gas_micro"])==(600000,750000,20000),"not native 60")
        if attempt is not None:
            fields(attempt,"amount","method","bps","event")
            require(type(attempt["amount"]) is int and attempt["amount"]==row["amount"],"attempt amount")
            require(attempt["method"]=="order" and type(attempt["bps"]) is int
                    and attempt["bps"]==74,"attempt method")
            require(type(attempt["event"]) is str and attempt["event"],"attempt event")
        status="assigned_no_attempt" if attempt is None else "assigned_attempt_recorded"
    else:
        require(d["method"] is None and d["bps"] is None and attempt is None,"held instruction")
        status="held" if first else "repeat"
    return dict(position=d["position"],slot=d["slot"],first=first,assigned=intent,
                status=status,reason=reason,nominal=category,amount_raw=row["amount"],
                gas_micro=d["gas_micro"],reference_raw=d["target_10"],
                missing=result["missing"])


def audit(observations,detail,research=None):
    """Decoded anonymous mappings. An interrupted record stays unresolved."""
    fields(observations,"cycles")
    fields(detail,"diagnostics")
    if research is not None:
        fields(research,"scheduled")
        require(research["scheduled"]==["Order"]*12,"registration")
    indexed=_index(detail["diagnostics"])
    cycles=observations["cycles"]
    require(type(cycles) is list and len(cycles)<=12,"cycles")
    seen=set()
    output=[]
    unknown=[]
    previous=0
    uncertain_order=False
    for cycle in cycles:
        fields(cycle,"position","rows")
        p=cycle["position"]
        integer(p,1,12)
        require(p>previous,"cycle ordering")
        if p>previous+1:
            unknown.extend(range(previous+1,p))
            uncertain_order=True
        previous=p
        rows=cycle["rows"]
        if rows is None:
            unknown.append(p)
            uncertain_order=True
            continue
        require(type(rows) is list and len(rows)<=3,"row set")
        pos_seen=set()
        for rank,row in enumerate(rows,1):
            fields(row,"slot")
            slot=row["slot"]
            integer(slot,1,3)
            require(slot==rank,"slot order")
            if "selected" in row:
                require(row["selected"] is True,"nonoriginal slot")
            d=indexed.pop((p,slot),None)
            if "coin" not in row or "pool" not in row or row["coin"] is None or row["pool"] is None:
                uncertain_order=True
            else:
                integer(row["coin"],1,36)
                integer(row["pool"],1,36)
                require(row["coin"] not in pos_seen,"duplicate candidate")
                pos_seen.add(row["coin"])
            if uncertain_order or d is None:
                documented=(row.get("preflight") is True or (d is not None and d.get("reason")=="assigned"))
                output.append(dict(position=p,slot=slot,assigned=True if documented else None,status="unresolved"))
            else:
                fields(row,"amount","preflight","attempt")
                output.append(_assess(row,d,row["coin"] not in seen))
            if "coin" in row and type(row["coin"]) is int:
                seen.add(row["coin"])
    unknown.extend(range(previous+1,13))
    require(not indexed,"orphan diagnostics")
    unresolved=sum(r["status"]=="unresolved" for r in output)
    return dict(schedule_checked=research is not None, unknown_positions=unknown,
                assigned=sum(r["assigned"] is True for r in output),
                unresolved_slots=unresolved,
                sizing_reconciled=not unknown and not unresolved and research is not None,
                items=output)


def fixture():
    # Synthetic test only. No success, price fields or route instructions.
    rows=[dict(slot=1,coin=1,pool=1,selected=True,amount=600000,preflight=True,
               attempt=dict(method="order",bps=74,amount=600000,event="entry_refused")),
          dict(slot=2,coin=2,pool=2,selected=True,amount=400000,preflight=False,attempt=None)]
    inputs=dict(liquidity_usd=50000,whale_wallets=None,btc_change_pct=-2.,sol_change_pct=-3.,
                volatility_pct=12.)
    diags=[dict(position=1,slot=1,features=inputs,target_8=600000,target_10=750000,gas_micro=20000,
                reason="assigned",method="order",bps=74),
           dict(position=1,slot=2,features=dict(inputs,sol_change_pct=None),
                target_8=400000,target_10=500000,gas_micro=30000,
                reason="macro_missing",method=None,bps=None)]
    return dict(cycles=[dict(position=i,rows=rows if i==1 else []) for i in range(1,13)]), dict(diagnostics=diags)
