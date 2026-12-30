"""Preflight, freeze and release. All target calculations are fixed in this file and its locked dependencies."""
from collections import Counter
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import (HERE, PLAN, STUDY, GROUP, EXTENSION, LEFT, RIGHT, MONTHS, HOUR, old, policy, stamp,
                    shift, extension, read, save, sha, decode, encoded, require, previous)
from experiment import (FIXTURE, CASES, ROLES, preflight, features, calendars, diagnostic, run_accounts)

FILES = ("Plan.md","inputs.py","experiment.py","study.py","InitialClock.md","InitialClock.txt")
SAMPLES = ("FixtureRole11Calendar.json","JulyScores.csv","Preflight.json")
SUMMARIES = ("Accounts","Choices","Controls","Attribution","Tests")
LEDGERS = ("Scores","Months","Positions","Reviews")


def compact(data):
    return (json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def iso(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%dT%H:%MZ") if t else None


def digest_map(names):
    return {name:sha(read(HERE/name)) for name in names}


def csv_file(label,rows):
    # Preserve the old empty table schema when a calendar has no possible purchase.
    if rows:
        return old.table(rows)
    return previous(label+".csv").split(b"\n",1)[0]+b"\n"


def table_for(results,group,phase):
    """One row per decision under the standard monthly account, with all twelve prior scores."""
    relevant = lambda label:[r for r in results[label] if r["group"]==group and r["phase"]==phase
            and r["cost"]=="standard" and r["policy"]=="Monthly" and r["sizing"]=="Growth"]
    account, = relevant("Accounts")
    orders,slots = relevant("Positions"),relevant("Reviews")
    records = []
    for monthly in account["months"]:
        label = monthly["month"]
        role = monthly["role"]
        start,stop = stamp(label),stamp(shift(label,1))
        history = [s for s in results["Scores"] if s["phase"]==phase and s["month"]==label]
        candidates = [s for s in history if s["score"] is not None]
        unavailable = [str(s["role"]) for s in history if s["score"] is None]
        original = [s for s in candidates if s["chosen"]]
        first = original[0] if original else None
        active = [r for r in slots if r["month"]==label]
        purchases = [o for o in orders if start<=o["entry"]<stop]
        closed = [o for o in orders if o["net"] is not None and start<=o["observed"]<stop]
        prior = [o for o in closed if o["entry"]<start]
        sizes = [o["stake"]//10_000 for o in purchases]
        trans = Counter(x["action"] for x in active)
        require(len(history)==12 and len(original)==int(role>0))
        require(len(purchases)==monthly["purchases"] and len(closed)==monthly["sales"])
        require(sum(o["net"] for o in closed)==monthly["known_net"])
        net = monthly["net"]
        record = dict(group=group,phase=phase,month=label,prior_month=shift(label,-1),
            source_phase=history[0]["source_phase"],role=role,
            role_name=results["Tests"]["roles"][role-1] if role else "Cash",
            roles_eligible=len(candidates),roles_excluded=" ".join(unavailable),
            roles_positive=sum(r["score"]>0 for r in candidates),
            prior_chosen_net=first["score"] if first else None,prior_chosen_sales=first["closed"] if first else None,
            prior_last_known_utc=iso(first["latest_known"]) if first else None,
            prior_best_with_sales_net=max((r["score"] for r in candidates if r["closed"]),default=None),
            prior_sales_eligible=sum(r["closed"] for r in candidates),
            prior_pending=sum(r["pending"] for r in history),prior_boundary=sum(r["boundary"] for r in history),
            prior_canceled=sum(r["no_entry"] for r in history),prior_unpriced_roles=len(unavailable),
            opening_settled=monthly["opening_settled"],purchases=len(purchases),sales=len(closed),
            first_ticket_cents=sizes[0] if sizes else None,minimum_ticket_cents=min(sizes,default=None),
            maximum_ticket_cents=max(sizes,default=None),brought_forward_sales=len(prior),
            brought_forward_role=prior[0]["role"] if prior else None,
            brought_forward_symbol=prior[0]["symbol"] if prior else None,
            brought_forward_net=sum(o["net"] for o in prior),gross=sum(o["gross"] for o in closed),
            costs=sum(o["fees"] for o in closed),known_net=monthly["known_net"],net=net,
            realized_pct=None if net is None else round(100*net/monthly["opening_settled"],9),
            ending_settled=monthly["ending_settled"],outside_cash=monthly["available"],
            debit=monthly["debits"],receipts=monthly["receipts"],carried_role=monthly["carried_role"],
            span_hours=(stop-start)//HOUR,exposed_hours=monthly["exposed_hours"],reviews=len(active),
            scheduled=sum(r["scheduled"] for r in active),cash_instruction=trans["cash"],
            idle=sum(r["action"] not in ("bought","halted","censored") and r["held_role"] is None for r in active),
            busy=sum(r["held_role"] is not None and r["action"]!="halted" for r in active),
            halted=trans["halted"]+trans["censored"],entry_canceled=trans["no_entry"],
            funding_denied=monthly["blocked"],overlap=trans["overlap"],
            raw_expected=(stop-start)//HOUR*7,raw_missing=0,
            **{f"prior_net_{r['role']:02}":r["score"] for r in history})
        require(record["idle"]+record["busy"]+record["purchases"]+record["halted"]==record["reviews"])
        records.append(record)
    return records


def details(results):
    rows = []
    for account in results["Accounts"]:
        keys = {k:account[k] for k in ("group","phase","policy","sizing","cost")}
        orders = [o for o in results["Positions"] if all(o[k]==v for k,v in keys.items())]
        closed = [o for o in orders if o["net"] is not None]
        sale = max((o for o in closed if o["net"]>0),key=lambda o:o["net"],default=None)
        asset = max((k for k,v in account["per_asset"].items() if v>0),key=account["per_asset"].get,default=None)
        month = max((m for m in account["months"] if m["known_net"]>0),key=lambda m:m["known_net"],default=None)
        if account["complete"]:
            require(account["net"]-(sale["net"] if sale else 0)==account["without_best"])
            require(account["net"]-(month["net"] if month else 0)==account["without_month"])
            require(account["net"]-account["per_asset"].get(asset,0)==account["without_asset"])
        rows.append(dict(**keys,complete=account["complete"],net=account["net"],final=account["final"],
                   sales=account["sales"],fees=account["fees"],gross=account["gross"],drawdown_pct=account["drawdown_pct"],
                   best_sale=sale["net"] if sale else None,symbol=sale["symbol"] if sale else None,
                   entry_utc=iso(sale["entry"]) if sale else None,sale_utc=iso(sale["observed"]) if sale else None,
                   without_best=account["without_best"],best_asset=asset,best_asset_net=account["per_asset"].get(asset),
                   best_asset_sales=account["count_by_asset"].get(asset),without_asset=account["without_asset"],
                   best_month=month["month"] if month else None,best_month_net=month["known_net"] if month else None,
                   best_month_sales=month["sales"] if month else None,without_month=account["without_month"]))
    return rows


def fixture():
    history,books,proof,fixed = preflight()
    require(sha(compact(fixed))==FIXTURE and proof["july_hours"]==5208)
    require(len(proof["old_absent_mood_review_hours"])==4)
    # Exercise the reporting branch on the previously published broad accounts.
    prior = run_accounts(books,("validation","later"))
    checks = details(prior)
    for phase in ("validation","later"):
        rows = table_for(prior,GROUP,phase)
        prior_rows = [r for r in csv.DictReader(previous("Choices.csv").decode().splitlines())
                      if r["group"]==GROUP and r["phase"]==phase]
        require(len(rows)==len(prior_rows)==6)
        for a,b in zip(rows,prior_rows):
            for name in set(a).intersection(b):
                require(("" if a[name] is None else str(a[name]))==b[name],"original readback "+name)
    proof["prior_contribution_checks"]=len(checks)
    samples = {"FixtureRole11Calendar.json":compact(fixed),
               "JulyScores.csv":old.table(proof["july_standard_scores"]),"Preflight.json":encoded(proof)}
    return history,books,samples


def sealed():
    return encoded(dict(project="PIP-201",inputs=digest_map(FILES),proof=digest_map(SAMPLES),
        prior_study=STUDY,old_plan=old.PLAN,old_receipt=old.RECEIPT,protocol=old.ORIGINAL,
        period=[LEFT,RIGHT],first_evidence="2026-07",roles=list(ROLES),charges=CASES))


def prove(mode):
    history,books,samples = fixture()
    for name,blob in samples.items():
        if mode=="lock":
            save(name,blob)
        else:
            read(HERE/name,sha(blob))
    lock = sealed()
    if mode=="lock":
        save("Freeze.json",lock)
    else:
        read(HERE/"Freeze.json",sha(lock))
    print("Original comparisons matched",sha(lock),flush=True)
    return history,books,sha(lock)


def produce(history,reference,manifest_sha):
    tape,coverage=extension(history,manifest_sha)
    frames,digest = features(history,tape)
    require(len(frames)==488 and frames[0][0]==168)
    require(tape.start+frames[0][0]*HOUR==stamp(LEFT))
    require(tape.start+frames[-1][0]*HOUR==stamp(RIGHT)-6*HOUR)
    signal = diagnostic(history,tape,frames,EXTENSION)
    books = calendars(history,tape,frames,(EXTENSION,))
    books["calendars"].update({k:v for k,v in reference["calendars"].items() if k.startswith("majors/later/")})
    books["controls"]["majors/later"] = reference["controls"]["majors/later"]
    books.update(plan=PLAN,prior_study=STUDY,coverage=coverage,feature_hash=digest)
    results = run_accounts(books,(EXTENSION,))
    require(old.table(results["Scores"][:12])==read(HERE/"JulyScores.csv"),"July choice changed")
    require(list(results["Choices"]["majors/extension"])==list(MONTHS))
    require(results["Tests"]["reviews"]==8784 and results["Tests"]["accounts"]==18)
    require(results["Tests"]["account_months"]==72 and results["Tests"]["scored_role_months"]==48)
    require(results["Tests"]["missing_purchases"]==0 and results["Tests"]["missing_schedules"]==0,
            "unresolved position or calendar")
    require(books["checks"]["standard_no_entry"]==books["checks"]["standard_unknown"]==0,
            "source interruption")
    require(all(r["known_net"]==r["net"] for r in results["Months"]))
    output = {name+".json":encoded(results[name]) for name in SUMMARIES}
    output.update({name+".csv":csv_file(name,results[name]) for name in LEDGERS})
    output["Calendars.json"]=encoded(books)
    output["Role11Calendar.json"]=compact(signal)
    output["Choices.csv"]=old.table(table_for(results,GROUP,EXTENSION))
    output["Concentration.csv"]=old.table(details(results))
    output["Coverage.json"]=encoded(dict(**coverage,features=digest,first=stamp(LEFT),
        right=stamp(RIGHT),review_slots=len(frames),entry_clock=books["checks"],
        paper_reviews=sum(r["audit"]["reviews"] for k,r in books["calendars"].items()
                          if k.startswith("majors/extension/")),
        shadow_gaps=books["checks"]["standard_unknown"],shadow_canceled=books["checks"]["standard_no_entry"]))
    return output


def release(lock_sha,manifest_sha):
    # The release arguments are supplied only after both independent freezes and operator approval.
    require(all(re.fullmatch(r"[a-f0-9]{64}",x) for x in (lock_sha,manifest_sha)))
    require(not (HERE/"Failure.json").exists(),"previous failure retained")
    read(HERE/"Freeze.json",lock_sha)
    require(sha(sealed())==lock_sha,"method changed")
    history,reference,replay = prove("check")
    require(replay==lock_sha)
    authority = save("Release.json",encoded(dict(freeze=lock_sha,manifest=manifest_sha)))
    try:
        blobs = produce(history,reference,manifest_sha)
        files = {name:save(name,raw) for name,raw in blobs.items()}
        outcome = encoded(dict(freeze=lock_sha,manifest=manifest_sha,release=authority,files=files))
        print("Completed",save("Computed.json",outcome))
    except Exception as exc:
        if not (HERE/"Computed.json").exists():
            stop = exc.__traceback__
            while stop.tb_next is not None:
                stop = stop.tb_next
            r = dict(freeze=lock_sha,manifest=manifest_sha,state="inconclusive",reason=type(exc).__name__,
                     file=Path(stop.tb_frame.f_code.co_filename).name,line=stop.tb_lineno)
            if isinstance(exc,ValueError) and stop.tb_frame.f_code.co_name=="require":
                r["description"]=str(exc)[:150]
            save("Failure.json",encoded(r))
        raise


if __name__=="__main__":
    old.runtime()
    args = sys.argv[1:]
    if args in (["lock"],["check"]):
        prove(args[0])
    else:
        require(len(args)==3 and args[0]=="run","expected lock, check or run and two release digests")
        release(args[1],args[2])
