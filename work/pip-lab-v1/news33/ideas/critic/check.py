"""Fictional endpoints only. Independent ratio arithmetic and explicit dates."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
CONTRACT = "5898ce17d7cc6182f4a4074c0b27c0ad85b4464c8182afe05dddd98874fa7f73"
PLAN = "3684804402a4cf5bc6e31249d480586cd1fff4b18e829a578b1087ca7e231fcc"
SESSIONS = ["2026-09-%02d"%day for day in (3,4,8,9,10,11,14,15,16,17,18,21,22)]
STOCK = "FICTION-A"
BASE = "SPY"


def event(index=1, **custom):
    original = dict(accession=f"9999999999-26-{index:06d}",issuer="sec:cik:9999999999",
                    period="2026-06-30",form="10-Q",filed="2026-09-04",
                    published_utc="2026-09-04T10:00:00Z",seen_utc="2026-09-04T10:01:00Z",
                    membership_asof="2026-09-04T10:01:00Z",security=STOCK,point_in_time=True)
    return dict(original,**custom)


def bar(k, asset, amount):
    return dict(session=SESSIONS[k],security=asset,currency="USD",adjusted_close=amount)


def bars():
    return [bar(k, asset, raw)
            for asset, prices in (
              (STOCK,("1000","1","100","90","80","90","100","105","87","301","201","500","800")),
              (BASE,("20","99","50","40","30","40","50","51","41","100","80","20","10")))
            for k,raw in enumerate(prices)]


def pnl(first, last):
    # Buy and sell charge fractions combine to 1999/2001 on the initial $999.
    return 999*Fraction(1999,2001)*Fraction(last)/Fraction(first)-1001


def rounded(q):
    n=round(q*100000000)
    whole, tail=divmod(abs(n),100000000)
    return ("-" if n<0 else "")+f"{whole}.{tail:08d}"


def require(condition, name):
    if not condition:
        raise AssertionError(name)


def verify_pair(r, k, stock, benchmark):
    require(r["status"]=="scored" and (r["entry"],r["exit"])==(SESSIONS[k],SESSIONS[k+5]), "dates")
    a,b=pnl(*stock),pnl(*benchmark)
    for field,expected in (("stock_net",a),("benchmark_net",b),("excess",a-b)):
        require(r[field]==rounded(expected), (field,r[field],rounded(expected)))


def withheld(r):
    return r["status"]!="scored" and all(r[k] is None for k in ("stock_net","benchmark_net","excess"))


def challenge(study):
    results={}

    def test(name, events=None, sessions=None, inputs=None, mode="normal"):
        args=deepcopy((events if events is not None else [event()],
                       sessions if sessions is not None else SESSIONS,
                       inputs if inputs is not None else bars()))
        try:
            out=study(*args)
        except ValueError:
            require(mode in ("invalid","invalid_or_hold"),name)
            results[name]="invalid"
            return
        require(mode!="invalid",name)
        keys=[x["accession"] for x in out]
        require(keys==sorted(set(keys)),(name,"duplicate or order"))
        if mode in ("hold","invalid_or_hold"):
            require(len(out)==1 and withheld(out[0]),name)
        results[name]=[r["status"] for r in out]
        return out

    reference=test("exact_membership")
    require(len(reference)==1 and reference[0]["accession"]==event()["accession"],"baseline")
    verify_pair(reference[0],2,("100","105"),("50","51"))
    for key,changes in (
            ("no_documented_hour",dict(published_utc=None)),
            ("seen_exact_release",dict(published_utc="2026-09-04T10:01:00Z")),
            ("seen_during_holiday",dict(seen_utc="2026-09-07T23:59:59Z"))):
        verify_pair(test(key,[event(**changes)])[0],2,("100","105"),("50","51"))
    delayed=event(2,seen_utc="2026-09-08T00:00:00Z")
    verify_pair(test("received_later",[delayed])[0],3,("90","87"),("40","41"))
    test("late_membership",[event(membership_asof="2026-09-04T10:01:01Z")],mode="hold")
    test("survivor_only",[event(point_in_time=False)],mode="hold")
    test("release_after_seen",[event(published_utc="2026-09-04T10:01:01Z")],mode="hold")
    test("no_forward_data",[event(seen_utc="2026-09-22T12:00:00Z")],mode="hold")
    test("truncated_left",sessions=SESSIONS[2:],inputs=[r for r in bars() if r["session"]>=SESSIONS[2]],mode="hold")
    test("truncated_right",sessions=SESSIONS[:7],inputs=[r for r in bars() if r["session"]<SESSIONS[7]],mode="hold")

    for asset in (STOCK,BASE):
        for k in (2,7):
            subset=[b for b in bars() if (b["security"],b["session"])!=(asset,SESSIONS[k])]
            test("missing_"+asset+"_"+str(k),inputs=subset,mode="hold")
            test("wrong_id_"+asset+"_"+str(k),inputs=subset+[bar(k,asset+".OTHER","80")],mode="hold")
    for key, replacement in (("currency",{"currency":"ILS"}),("zero",{"adjusted_close":"0"}),
                             ("numeric",{"adjusted_close":100}),("unknown",{"adjusted_close":None})):
        inputs=bars()
        inputs[2].update(replacement)
        test("bad_bar_"+key,inputs=inputs,mode="invalid_or_hold")
    for key,value in (("security",None),("security",""),("point_in_time",1),("issuer","")):
        test("bad_"+key+"_"+str(value),[event(**{key:value})],mode="invalid_or_hold")

    only=[b for b in bars() if b["session"] in (SESSIONS[2],SESSIONS[7])]
    verify_pair(test("endpoints_only",inputs=only)[0],2,("100","105"),("50","51"))
    data=bars()
    for b in data:
        if b["session"]>SESSIONS[7]:
            b["adjusted_close"]="0.0001"
    require(test("later_prices_irrelevant",inputs=data)==reference,"future read")
    flat=bars()
    flat[7]["adjusted_close"]="100"
    flat[20]["adjusted_close"]="50"
    verify_pair(test("flat_cost",inputs=flat)[0],2,("100","100"),("50","50"))
    flat[7]["adjusted_close"]="100.2"
    verify_pair(test("gross_gain_net_loss",inputs=flat)[0],2,("100","100.2"),("50","50"))

    copy=event()
    require(test("identical_copy",[copy,event()])==reference,"dedup")
    test("conflicting_accession",[event(),event(security="FICTION-B")],mode="invalid")
    require(test("amendment",[event(form="10-Q/A")])==[],"amendment")
    require(test("other_form",[event(form="10-K")])==[],"annual")
    require(test("first_observation",[delayed,event()])==reference,"first observation")
    later_filed=event(1,seen_utc="2026-09-08T00:00:00Z",filed="2026-09-08",published_utc=None)
    earlier_filed=event(2,seen_utc="2026-09-08T00:00:00Z")
    chosen=test("earlier_filed",[later_filed,earlier_filed])
    require(len(chosen)==1 and chosen[0]["accession"]==earlier_filed["accession"],"file date")
    require(test("accession_tie",[event(2),event()])==reference,"accession tie")
    missing=event(security="FICTION-REMOVED")
    first=test("no_successful_replacement",[delayed,missing],mode="hold")
    require(first[0]["accession"]==missing["accession"],"success substituted")
    gone=event(3,issuer="sec:cik:9999999998",security="FICTION-REMOVED")
    mixed=test("retain_unavailable",[gone,event()])
    require(len(mixed)==2 and mixed[0]==reference[0] and withheld(mixed[1]),"survival selection")
    require(test("order_invariance",[event(),gone],inputs=bars()[::-1])==mixed,"changed by order")
    test("misordered_sessions",sessions=SESSIONS[::-1],mode="invalid")
    test("repeated_session",sessions=SESSIONS[:2]+SESSIONS[1:],mode="invalid")
    test("bad_accession_flag",[event(),event(point_in_time=1)],mode="invalid")
    test("bad_accession_reversed",[event(point_in_time=1),event()],mode="invalid")
    test("bad_accession_float",[event(),event(point_in_time=1.0)],mode="invalid")
    test("unknown_membership",[event(membership_asof=None)],mode="hold")
    test("benchmark_as_stock",[event(security=BASE)],mode="hold")
    test("future_filed",[event(filed="2026-09-08")],mode="invalid_or_hold")
    test("future_period",[event(period="2026-09-30")],mode="invalid_or_hold")
    test("malformed_observation",[event(seen_utc="2026-09-04T10:01:00")],mode="invalid")
    test("missing_observation",[event(seen_utc=None)],mode="invalid_or_hold")
    require(test("same_price_copy",inputs=bars()+[bar(2,STOCK,"100.00")])==reference,"equal bar")
    clash=bars()+[bar(7,BASE,"909"),bar(7,BASE,"51")]
    test("contradictory_price",inputs=clash,mode="invalid_or_hold")
    test("contradictory_price_reversed",inputs=clash[::-1],mode="invalid_or_hold")
    test("same_issuer_other_period",[event(),event(2,period="2026-03-31")])
    require(results["same_issuer_other_period"]==["scored","scored"],"incorrect grouping")
    return dict(synthetic=True,count=len(results),cases=results,reference=reference[0],
                flat=rounded(pnl("100","100")),small_gain=rounded(pnl("100","100.2")))


def sealed(module):
    study,digest=module["sealed_study"],module["digest"]
    enrolled=[event(),event(3,issuer="sec:cik:9999999998",security="FICTION-REMOVED")]
    events_pin,calendar_pin=digest(enrolled),digest(SESSIONS)
    result=study(enrolled,SESSIONS,bars(),events_pin,calendar_pin)
    pair=result["rows"]
    require(result["summary"]==dict(events=2,measured=1,missing=1,mean_net=None,
                                    mean_excess=None,wins=None,passed=None),"partial aggregate")
    require(len(pair)==2 and withheld(pair[1]),"complete enrollment")
    verify_pair(pair[0],2,("100","105"),("50","51"))
    truncated=SESSIONS[:2]+SESSIONS[3:]
    updated=[b for b in bars() if b["session"]!=SESSIONS[2]]
    rejected=[]
    for name,events,calendar,prices in (
            ("remove_first_session",enrolled,truncated,updated),
            ("remove_intermediate",enrolled,SESSIONS[:5]+SESSIONS[6:],
             [b for b in bars() if b["session"]!=SESSIONS[5]]),
            ("substitute_session",enrolled,SESSIONS[:2]+["2026-09-07"]+SESSIONS[3:],updated),
            ("drop_missing",enrolled[:1],SESSIONS,bars()),
            ("drop_success",enrolled[1:],SESSIONS,bars()),
            ("substitute_identity",[enrolled[0],dict(enrolled[1],security=STOCK)],SESSIONS,bars()),
            ("substitute_membership",[event(point_in_time=False),enrolled[1]],SESSIONS,bars()),
            ("move_seen",[event(seen_utc="2026-09-08T10:01:00Z"),enrolled[1]],SESSIONS,bars())):
        try:
            study(events,calendar,prices,events_pin,calendar_pin)
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError(name)
    # Recomputed digests cannot establish that the input calendar was complete.
    replay=study(enrolled,truncated,updated,events_pin,digest(truncated))["rows"]
    verify_pair(replay[0],3,("90","87"),("40","41"))
    comparisons={}
    for label,ends in (("empty",()), ("flat",("100",)),("slight",("102.0000000001",)),
                       ("parity",("102",)), ("no_majority",("110","101")),
                       ("wins_negative_excess",("103","103","98")),("passes",("105","103","101")),
                       ("loss_beats_benchmark",("100.2",))):
        roster=[]
        proxy="98" if label=="loss_beats_benchmark" else "102"
        prices=[bar(2,BASE,"100"),bar(7,BASE,proxy)]
        for i,end in enumerate(ends,1):
            stock="FICTION-AGG-"+str(i)
            roster.append(event(i,issuer=f"sec:cik:{9999999999-i:010d}",security=stock))
            prices.extend([bar(2,stock,"100"),bar(7,stock,end)])
        summary=study(roster,SESSIONS,prices,digest(roster),calendar_pin)["summary"]
        size=len(roster)
        expected=dict(events=size,measured=size,missing=0,mean_net=None,mean_excess=None,
                      wins=None,passed=None)
        if size:
            net=sum(pnl("100",v) for v in ends)/size
            over=net-pnl("100",proxy)
            wins=sum(Fraction(x)>Fraction(proxy) for x in ends)
            expected.update(mean_net=rounded(net),mean_excess=rounded(over),wins=wins,
                            passed=net>0 and over>0 and wins>size//2)
        require(summary==expected,(label,summary,expected))
        comparisons[label]=summary
    return dict(changes_rejected=rejected,enrolled_rows=len(pair),aggregates=comparisons,
                stored_calendar_entry=pair[0]["entry"],recomputed_calendar_entry=replay[0]["entry"])


def check():
    require(sha256((HERE.parents[1]/"Contract.md").read_bytes()).hexdigest()==CONTRACT,"contract")
    require(sha256((HERE.parent/"Plan.md").read_bytes()).hexdigest()==PLAN,"plan")
    module=HERE.parent/"forward.py"
    require(sha256(module.read_bytes()).hexdigest()=="09d1d2b4a5bd761edfd34aa1cf12f2980d9d77e315311aba1ef91b0d234f5a46","revision")
    code=run_path(str(module))
    initial=run_path(str(HERE/"witness.py"))["original"]()
    return dict(contract=CONTRACT, plan=PLAN, program=sha256(module.read_bytes()).hexdigest(),
                initial_status={k:v[0]["status"] for k,v in initial.items()},
                results=challenge(code["study"]),sealed=sealed(code))


if __name__=="__main__":
    print(json.dumps(check(),indent=2,sort_keys=True))
