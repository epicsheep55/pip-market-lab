"""Signed AAPL price-pair verification. Read-only. No SDK or data collector imports."""
from collections import Counter
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json,runpy

HERE=Path(__file__).resolve().parent
FIRST=HERE.parent/"entry"
EXIT="a94c20ba2455fbcea1c0f61c93f4fa26ff6723cd0d98c7d2202abd0670ecb0ee"
RESULT="3c1339533eeea2fb0ff126e3afd314654cc0f82a2097b58e823db40b26b7141a"
LOCK="d88e4a8cb0702f2e42d0561be8b150ef19a9a5782f542ae861a6146fb2265cca"


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def read(path,pin):
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==pin,path.name)
    return raw


def verify():
    read(FIRST/"verify.py","f892d864b9b411d0aae3f72e98050e4cb0a3e9343080fc3c3392b51991ce6b38")
    receipt=json.loads(read(FIRST/"Receipt.json","5f3cc68c20495118e42ad7c54bedb55c4f21c1a99371dbf114e5ea4c9a9f54c5"))
    entry=runpy.run_path(str(FIRST/"verify.py"))
    m,opened,p,_=entry["reproduce"]()
    need(LOCK==receipt["opening_seal"]==m["seal"](opened) and
         receipt["original"]==m["opening_receipt"](opened),"sealed entry")
    # Fix all arithmetic before consulting the operator's return fields.
    tape=read(entry["OPERATOR"]/"Exit.json",EXIT)
    out=m["packet"](tape,EXIT,"exit",entry["READER"])
    q=out.quotes["AAPL"]
    ns=m["utc_ns"]
    elapsed=ns(out.receipt)-ns(opened.receipt)
    need(13*60*10**9<=elapsed==896165506100<=17*60*10**9,"exact interval")
    need(out.receipt=="2026-12-30T17:53:06.283775400Z" and
         ns(out.receipt)-ns(q.stamp)==1383941128 and ns(q.stamp)>ns(p.stamp),"clock")
    need(q.bid==F("338.76") and q.ask==F("338.86") and q.b_size==40,"prices")
    result=m["finish"](opened,LOCK,out)
    need(result["completed"]==8 and result["outstanding"]==result["missing_selection"]==0,"closure")
    observed=json.loads(tape)["quote_page"]["quotes"]
    need(set(observed)==set(m["ROSTER"]),"roster")
    counts=Counter({"instrument under review":len(observed)-len(m["SYMBOLS"]),"passes screen":len(out.quotes)})
    for symbol,reason in out.missing.items():
        if reason=="quote age":
            age=ns(out.receipt)-ns(observed[symbol]["t"])
            counts["old" if age>90*10**9 else "over 5 seconds"]+=1
        else:
            need(reason=="wide","alternate exclusion")
            counts["over 25 bp"]+=1
    ranking=sorted(out.quotes,key=lambda s:(out.quotes[s].spread_bp,s))
    operator=json.loads(read(entry["OPERATOR"]/"Result.json",RESULT))
    need(operator["exit_passed"]==ranking and operator["exit_counts"]==dict(counts),"coverage")
    need(operator["research_only"] is True and operator["orders"]==0 and
         operator["exit_sha256"]==EXIT and operator["selection_sha256"]==entry["SELECTION"] and
         operator["duration_ns"]==elapsed and operator["entry"]==opened.receipt and
         operator["exit"]==out.receipt and operator["same_exposure"] is True and
         operator["picks"]=={"all":"AAPL","tagged":"AAPL"},"scope")
    ours={("all" if r["group"]=="all" else "tagged",
           "one_dollar" if r["kind"]=="dollar" else r["kind"],r["bps"]):r for r in result["rows"]}
    need(len(ours)==len(operator["rows"])==12,"coverage")
    exceptions=[]
    compact=[]
    compared=0
    for other in operator["rows"]:
        key=(other["selection"],other["case"],other["per_side_bps"])
        row=ours.pop(key)
        selection,kind,bp=key
        qty=F(row["quantity_exact"])
        need(other["unpriced"] is False and other["symbol"]==row["symbol"]=="AAPL","symbol or exit status")
        value=other["modeled_shares"]
        need(F(value)==round(qty,46) if kind=="one_dollar" else F(value)==qty,"quantity")
        fields={"start":"initial_usd","entry_cost":"debit_usd","cash_control":"cash_only_usd",
                "end":"end_usd","net":"net_usd","estimated_cash":"free_usd"}
        if qty:
            need(other["status"]=="illustrative round trip" and row["closed"] and q.b_size>=qty,"eligible exit")
            need(F(other["ask"])==p.ask and F(other["bid"])==q.bid and F(other["entry_mid"])==p.mid,"price match")
            fields.update(gross="gross_usd",fees="costs_usd",sale_credit="sale_credit_usd",
                          crossing="crossing_usd",midpoint_change="mid_move_usd")
            need(other["before_fees"]==m["decimal"](qty*(q.bid-p.ask)),"before fees")
            need(F(other["break_even_bid"])==round(F(row["break_even_bid_exact"]),10),"break-even")
            # Third identity excludes displayed cash rounding as a source of phantom cents.
            pnl=qty*(q.bid*(10000-bp)-p.ask*(10000+bp))/10000
            need(F(row["net_exact"])==pnl<0 and row["contribution_usd"]==row["net_usd"],"cash attribution")
        else:
            need(other["status"]=="80 cents below $1 minimum" and not row["closed"],"capped")
        for dest,source in fields.items():
            need(other[dest]==row[source],(key,dest))
            compared+=1
        winner_only=row["end_usd"] if F(row["net_usd"])<=0 else row["initial_usd"]
        need(other["without_single_winner"]==winner_only,"positive-only removal")
        if other["without_single_winner"]!=row["no_exposure_usd"]:
            exceptions.append(list(key))
        if selection=="all":
            compact.append({k:row[k] for k in ("kind","bps","status","quantity_exact","gross_usd","fee_usd",
                "free_usd","sale_gross_usd","sale_fee_usd","sale_credit_usd","mid_move_usd","crossing_usd",
                "costs_usd","net_usd","end_usd","no_exposure_usd")})
    need(not ours and len(exceptions)==8 and compared==112,"comparison coverage")
    return dict(research_only=True,orders=0,withdrawn_usd="0.000000",verified_brokerage_fills=0,
        entry_sha256=entry["ENTRY"],selection_sha256=entry["SELECTION"],opening_seal=LOCK,
        exit_sha256=EXIT,operator_result_sha256=RESULT,entry_utc=opened.receipt,exit_utc=out.receipt,
        duration_ns=elapsed,duration_seconds=format(D(elapsed)/10**9,"f"),exit_age_ns=ns(out.receipt)-ns(q.stamp),
        exit_bid_usd="338.76",exit_ask_usd="338.86",exit_bid_size=q.b_size,exit_eligible=ranking,
        exit_counts=dict(counts),ticker="AAPL",same_exposure=True,operator_rows=12,
        simulated_completions=8,blocked=4,distinct_exposed_size_cost_cases=4,
        matched_fixed_six_decimal_fields=compared,cash_discrepancies=0,
        positive_winner_only_mismatches=0,literal_removal_differences=exceptions,
        interpretation="No positive winner to remove. Removing the only exposure instead gives initial cash, as in cash_control.",
        single_selection=compact)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
