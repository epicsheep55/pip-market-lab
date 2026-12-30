"""Fail a cohort without losing the rest of the frozen matrix."""
import datetime as dt
import itertools as it
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import run

ORIGINAL = "97c5d5d4f5435839da47eb1db6f7342f618d422b8d609813baabcfe90bc4e00e"
SEAL = HERE/"ContinuationSeal.json"
PRIMARY = ("Accounts", "Months", "Orders", "Phases", "Positions", "Small")


def fixed():
    run.need(run.sha(run.SEAL)==ORIGINAL and run.pins()==json.loads(run.SEAL.read_bytes())["files"],"old seal")
    return {file.relative_to(HERE).as_posix():run.sha(file) for file in
            [run.SEAL,HERE/"Continuation.md",HERE/"continue_cohorts.py"]+[run.OUT/(k+".csv") for k in PRIMARY]}


def rejected(exc):
    run.need(str(exc)=="unfunded sale charges",str(exc))
    tb = exc.__traceback__
    while tb and tb.tb_frame.f_code.co_name!="sell":
        tb = tb.tb_next
    run.need(tb is not None, "wrong origin")
    loc = tb.tb_frame.f_locals
    b = loc["self"]
    attempted = [trade for trade in b.trades if trade["filled"]==loc["date"]]
    active = [r for r in b.months if r["active"]]
    failure = dict(**b.tags,refusal=loc["date"],reason=str(exc),completed_months=len(b.months),
                   trigger=b.trigger,trigger_value=b.trigger_value,active=len(active),
                   paid_before_stop=b.paid,full=sum(r["paid"]==4000. for r in active),
                   paid12_active=math.fsum(r["paid"] for r in active[:12]) if len(active)>=12 else None,
                   gain12_active=math.fsum(r["gain"] for r in active[:12]) if len(active)>=12 else None,
                   last_completed=b.months[-1]["month"],last_mark=b.last,free=b.free,protected=b.protected,
                   attempted_tickets=len(attempted),gross=sum(t["gross"] for t in attempted),
                   charges=sum(t["fee"] for t in attempted),cash_missing=-b.pending-b.free)
    run.need(failure["cash_missing"]>1e-6 and b.policy!="retain","unexpected failure")
    return failure,b.months


def redo(digest):
    run.need(run.sha(SEAL)==digest and fixed()==json.loads(SEAL.read_bytes())["files"],"continuation changed")
    try:
        run.score(ORIGINAL)
    except ValueError as exc:
        first = rejected(exc)[0]
        run.need((first["start"],first["refusal"])==("2016-06","2024-01-02"),"different stop")
    else:
        raise ValueError("original refusal disappeared")
    print("Original refusal and main journals reproduced.",flush=True)
    m = run.module("frozen",HERE/"model.py")
    prior = run.module("investments",run.PRIOR/"study.py")
    names,spans,archive = prior.history()
    schedule,signals,challenge = prior.make_schedules(names,spans)
    mo = {(r["strategy"],r["cost"],r["month"]):r for r in run.previous("Months")}
    ac = {(r["strategy"],r["cost"],r["start"],int(r["months"])):r for r in run.previous("Accounts")}
    checks, cohorts, failures, before = [], [], [], []
    for st,cost,start in it.product(m.STRATEGIES,m.FEES,(0,60)):
        b = m.run(spans,schedule,st,cost,"retain","normal",start)
        if start==0:
            for n,r in enumerate(b.months,1):
                checks.append(run.common_match(b,mo[st,cost,r["month"]],"month",n))
        checks.append(run.common_match(b,ac[st,cost,b.tags["start"],len(b.months)],"account",len(b.months)))
    for st,cost,policy,start in it.product(("drift","drift_no_best","qqq"),m.FEES,
                                           ("retain","soft","lock","float"),range(115)):
        try:
            b = m.run(spans,schedule,st,cost,policy,"normal",start)
        except ValueError as exc:
            fail,history = rejected(exc)
            failures.append(fail)
            before.extend(history)
            continue
        cohorts.append(run.summary(b))
        if policy=="retain":
            for n in (12,16):
                if n<=len(b.months):
                    checks.append(run.common_match(b,ac[st,cost,b.tags["start"],n],"account",n))
    run.need(len(cohorts)+len(failures)==2760 and failures[0]==first and len(checks)==2636,"coverage")
    run.need(fixed()==json.loads(SEAL.read_bytes())["files"],"input drift")
    files = {}
    for k in PRIMARY:
        file = run.OUT/(k+".csv")
        files[k]=dict(rows=len(file.read_bytes().splitlines())-1,sha256=run.sha(file))
    for k,rows in (("Cohorts",cohorts),("Controls",checks),("Failures",failures),("BeforeFailure",before)):
        files[k] = dict(rows=len(rows),sha256=run.save(run.OUT/(k+".csv"),rows))
    print(run.save(run.OUT/"Evidence.json",dict(seal=ORIGINAL,continuation=digest,files=files,
          archive=archive,challenge=challenge,signals=len(signals),tests=run.module("tests",HERE/"tests.py").check(m),
          attempted=2760,complete=len(cohorts),failed=len(failures),missing_selected=0,
          control_fields=sum(r["fields"] for r in checks),max_gap=max(r["max_gap"] for r in checks),
          first_refusal=first)))


if __name__=="__main__":
    run.need(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
             sys.dont_write_bytecode and __debug__,"use Python 3.12 -B -I -S")
    if sys.argv[1:]==["seal"]:
        run.need(not SEAL.exists() and not (run.OUT/"Cohorts.csv").exists(),"already sealed")
        print(run.save(SEAL,dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(),files=fixed())))
    elif len(sys.argv)==3 and sys.argv[1]=="score":
        redo(sys.argv[2])
    else:
        raise SystemExit("seal or score <seal sha256>")
