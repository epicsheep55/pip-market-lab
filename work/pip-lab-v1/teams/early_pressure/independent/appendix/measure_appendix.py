"""Reprice four precommitted historical ordinals in separate single-ticket books."""
from collections import Counter
from datetime import UTC,datetime
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
import details
from details import core,measure
from pricing import CAP,BASE as CASH,TICKET,rounded,gas,ceiling_test
from cash import run_basket

SAMPLES={"opening":("shifted",1380,[(5,35),(116,154)]),"late":("original",0,[(9,64),(31,91)])}
LOCKS={"Details-opening.json":"2f5df611ae632485c3611762b36091ed4b20b3ba043ab40d121eaf3e08d02c9e",
       "Details-late.json":"0e187e5fdb7f019d8a415e94c04edcc94abe9b664c60354a774e1e05421268b2",
       "Detailed-1.json":"36d1e5ad315c574073582285ca11d164e6355ff2140f37692b7372add0b29674"}


def save(name,record):
    body=(core.json.dumps(record,sort_keys=True,allow_nan=False,indent=2)+"\n").encode("ascii")
    target=HERE/name
    if not target.exists():
        with target.open("xb") as f:
            f.write(body)
    core.require(target.read_bytes()==body,"Appendix reproduction")


def freeze(mode):
    fingerprint=details.seal("verify")
    for name,h in LOCKS.items():
        core.require(core.sha(BASE/name)==h,"Previous confirmation changed")
    inputs={**LOCKS,"prior":fingerprint,"scope":core.sha(BASE.parent/"appendix"/"Scope.md"),
            "method":core.sha(Path(__file__)),"plan":core.sha(HERE/"Plan.md")}
    total,unknown=0,0
    for sample,(period,_,identities) in SAMPLES.items():
        archived=core.load(BASE/("Details-"+sample+".json"))["periods"]
        primary=core.load(BASE/(sample+".json"))["periods"]
        for key,row in archived.items():
            ordered=[(r["activity_rank"],r["pressure_rank"]) for r in row["75"]["witnessed"]
                     if r["double"]=="witnessed"]
            core.require(ordered==(identities if key==period else []),"Membership")
            total+=len(ordered)
            unknown+=primary[key]["moves"]["75"]["eligible"]["double"]["unknown"]
    core.require(total==4 and unknown==186,"Doubling status")
    if mode=="freeze" and not (HERE/"Before.json").exists():
        save("Before.json",dict(utc=datetime.now(UTC).isoformat(),inputs=inputs))
    core.require(core.load(HERE/"Before.json")["inputs"]==inputs,"Appendix seal changed")
    return core.sha(HERE/"Before.json")


def setup(path,rate):
    mark=path.prices[0]
    fee=gas(mark)
    target=rounded(mark,(298 if path.pool.extended else 293)*rate)
    bridge=rounded(mark,293*rate)
    reserve=TICKET+target+bridge+2*fee
    return dict(target=target,bridge=bridge,reserve=reserve,within_cap=reserve<=CAP,
                possible_stop=ceiling_test(mark,TICKET,target+bridge),
                initial_maximum=97*TICKET//100-fee,initial_basis=reserve-fee)


def profile(path,cut,passive,prior):
    mark=path.prices[0]
    fee=gas(mark)
    params={k:setup(path,r) for k,r in (("reuse",0),("new",2575),("october",5080))}
    checks=core.reverse(path.pool.tape[0],mark,cut)
    old=589000+200*((fee+99)//100)
    for name,item in checks.items():
        net=item["net_after_network"]
        item["receipt"]=None if net is None else net+2*fee
        item["rounded_pass"]=None if net is None else net+2*fee>=old
        item["reuse_change"]=None if net is None else net-TICKET
        item["december_change"]=None if net is None else net-TICKET-params["new"]["target"]-params["new"]["bridge"]
    core.require(checks["unchanged"]["receipt"]==path.quotes[0],"Lot changed in full reversal")
    observation=details.threshold_row(path)
    core.require(all(prior[k]==v for k,v in observation.items()),"Recomputed threshold changed")
    holds=[]
    for account in ("reuse","new"):
        for policy in ("clock","separate"):
            for coverage in ("strict","observed"):
                result=run_basket([path],account,cut,policy,coverage,passive)
                position=result["slots"][0]
                if "basis" in position:
                    core.require(position["basis"]==params[account]["initial_basis"],"First account charge")
                holds.append(result)
    return dict(cut=cut,record=observation,gas=fee,initial_setup=params,immediate=checks,
                net_floor=589000,rounded_screen=old,passive=passive,paths=holds)


def calculate(label):
    before=freeze(label)
    period,start,pairs=SAMPLES[label]
    appropriate=core.LATER if start else core.EARLIER
    older=core.load(appropriate/(label+".json"))["data"]
    original=core.load(BASE/(label+".json"))["periods"][period]
    known=core.load(BASE/("Details-"+label+".json"))["periods"][period]
    marks,stream,checks=core.public_reader(label)
    selected=core.Selection(core.m,start,marks)
    observed=Counter()
    for tick,event,_,node in stream:
        observed[node["tag"]]+=1
        if start<=tick<start+1265:
            selected.accept(tick,event,node)
    core.require(checks==older["filters"] and observed==older.get("full_tags",older["counts"]["tags"]),
                 "Archive classification")
    # Preserve the complete earlier period and all supplemental group fields before proceeding.
    details.prior={period:original}
    details.payload={period:{}}
    details.membership={}
    measure.original=core.describe
    core.describe=details.detail
    result=core.score(selected,older)
    core.require(result==original and details.payload[period]==known,"Primary period replay")
    verified={}
    for cut in (75,150):
        verified[cut]=core.price_archive(selected,cut,core.m,core.reverse)
    report=[]
    for activity,pressure in pairs:
        choice=selected.eligible[activity-1]
        core.require(choice is selected.order[pressure-1],"Rank mismatch")
        rates=[]
        for cut,tape in verified.items():
            expected,=[r for r in known[str(cut)]["witnessed"]
                       if r["activity_rank"]==activity and r["pressure_rank"]==pressure]
            rates.append(profile(tape[choice.key],cut,result["passive_per_ticket"],expected))
        report.append(dict(activity_rank=activity,pressure_rank=pressure,costs=rates))
    core.require(all(not c["initial_setup"]["october"]["within_cap"] for r in report for c in r["costs"]),
                 "Unexpected October funding")
    core.require(before==freeze(label),"Input drift")
    save(label+".json",dict(seal=before,period=period,admitted=0,cash=CASH,
                             funding=result["funding"],primary_exact=True,starts=report))


if __name__=="__main__":
    try:
        mode=sys.argv[1]
        if mode=="freeze":
            print("Appendix frozen",freeze(mode))
        else:
            calculate(mode)
            print("Matched prior period and measured appendix",mode)
    except Exception as exc:
        print("Stopped",type(exc).__name__)
        tb=exc.__traceback__
        while tb:
            print(Path(tb.tb_frame.f_code.co_filename).name,tb.tb_lineno)
            tb=tb.tb_next
        raise SystemExit(1)
