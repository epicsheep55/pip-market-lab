"""Recheck the sealed ten-job proof and the comparison with independently provided packet digests."""
from decimal import Decimal as D, localcontext, ROUND_FLOOR
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
OP=HERE.parents[1]/"operator"
PINS={
    "registry":"76c11a43e3de6b57e577e0825e53a389c1e68fe778f4104b32dd6bffe0abb112",
    "ten":"9d5ff9f81973761313a36fc7c62e33f241e64cd7d291b80e71b0f69265705bbd",
    "proof":"7b4c77fa37427d983bae4465cd107d03f26349008431d7d97be7eb88d92540c9",
    "check":"2daee182680cb4fbb51d5850d0389f885a3b921dac25408ccc1d1cacdd207c5f",
    "selection":"299545453c6ecaeaf7c8c16792bfabc91c87d2e9851aa9afd9c37ffd67b324c7",
    "exit":"a94c20ba2455fbcea1c0f61c93f4fa26ff6723cd0d98c7d2202abd0670ecb0ee"
}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(p, pin):
    need(p.resolve()==p and p.is_file(), "unexpected location")
    raw=p.read_bytes()
    need(sha256(raw).hexdigest()==pin, "retained bytes changed")
    return raw


def dollars(x):
    return format(x.quantize(D(".000001")),"f")


def economy(data):
    rows=data["rows"]
    independent=[r for r in rows if r["selection"]=="all"]
    tagged=[r for r in rows if r["selection"]=="tagged"]
    need(data["picks"]=={"all":"AAPL","tagged":"AAPL"} and len(independent)==len(tagged)==6,"exposures")
    need([dict(r,selection="tagged") for r in independent]==tagged,"duplicates differ")
    settled=[r for r in independent if r["case"]!="capped"]
    need({(r["ask"],r["bid"]) for r in settled}=={("340.06","338.76")},"price pair")
    need(data["exit_passed"].count("AAPL")==1,"missing exit name")
    details=[]
    with localcontext() as ctx:
        ctx.prec=72
        for r in independent:
            size,rate=r["case"],r["per_side_bps"]
            budget=D(40000 if size=="large" else 8)
            fee=D(rate)/10000
            if size=="capped":
                need(D(r["entry_cost"])==0 and D(r["end"])==budget and D(r["net"])==0,"blocked")
                details.append(dict(size=size,fee_bps=rate,cash_after=dollars(budget),net=dollars(D(0)),state="blocked"))
                continue
            ask,bid=D(r["ask"]),D(r["bid"])
            shares=(D(3900)/ask).quantize(D(".000001"),rounding=ROUND_FLOOR) if size=="large" else D(1)/ask
            debit=shares*ask*(1+fee)
            proceeds=shares*bid*(1-fee)
            fees=(ask+bid)*fee*shares
            loss=shares*(bid-ask)-fees
            expected={"gross":shares*ask,"entry_cost":debit,"sale_credit":proceeds,"fees":fees,
                      "before_fees":shares*(bid-ask),"net":loss,"estimated_cash":budget-debit,
                      "end":budget+loss,"without_single_winner":budget+min(D(0),loss)}
            need(all(r[k]==dollars(y) for k,y in expected.items()) and loss<0,"money mismatch")
            details.append(dict(size=size,fee_bps=rate,cash_after=dollars(budget+loss),net=dollars(loss),
                                gross=dollars(shares*ask),fees=dollars(fees),state="modeled_loss"))
    return dict(unique_symbol_windows=1,alternative_rows=12,distinct_scenario_rows=6,blocked_rows=4,
                modeled_rows_with_losses=8,results_per_selector=details,
                scope="Both selectors have exactly the same outcomes. No funded transaction or monthly estimate.")


def audit():
    for file,pin in json.loads(read(HERE/"Release.json",PINS["registry"])).items():
        read(HERE/file,pin)
    a=runpy.run_path(str(HERE/"verify.py"))
    v=a["previous"]()
    nine,old=a["verify_nine"](v)
    need(v["canonical"](nine)==(HERE/"NineProof.json").read_bytes(),"baseline")
    report=a["verify_ten"](v,old)
    sealed=read(HERE/"TenProof.json",PINS["proof"])
    need(v["canonical"](report)==sealed,"sealed proof differs")
    need(read(OP/"TenCheck.json",PINS["check"])==sealed+b"\n","operator variance")
    receipt=v["parse"](read(OP/"Ten.json",PINS["ten"]))
    start=max(job["began_ns"] for job in receipt["jobs"])
    end=min(job["finished_ns"] for job in receipt["jobs"])
    need(end-start==report["clocks"]["common_ns"]==45025700,"common clock")
    raw=read(OP/"paper/Result.json",report["usquote"]["sha256"]["reference_sha256"])
    data=v["parse"](raw)
    need(all(data[k+"_sha256"]==PINS[k] for k in ("selection","exit")),"supplied packet IDs")
    money=economy(data)
    return dict(pins=PINS,shared_elapsed_ns=end-start,begin_ns=start,end_ns=end,accounting=money,
        operator_matches_plus_line_feed=True,matching_job_digests=30,
        selection_and_exit_match_supplied_digests=True,raw_observations_reread=False,
        source_or_execution_confirmed=False,actual_orders=0,prior_nine_preserved=True)


if __name__=="__main__":
    checked=json.dumps(audit(),separators=(",",":"),sort_keys=True).encode("ascii")
    need(checked==(HERE/"Closed.json").read_bytes(),"closure changed")
    print(sha256(checked).hexdigest())
