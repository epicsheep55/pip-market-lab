"""Verify the released report independently of quote or source files. No new strategy is priced."""
import csv
from io import StringIO
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import (HERE, HOUR, GROUP, EXTENSION, MONTHS, LEFT, RIGHT, old, policy,
                    stamp, shift, require, read, save, sha, decode, encoded)
from study import sealed

FREEZE = "aeca74eadc6122e07a55d620b66b2577c859eeb5f51b2129356c265cf9c78227"
INITIAL = ("policy","sizing","cost")
DOLLAR = 1_000_000


def datestr(sec):
    return old.month(int(sec))


def keys(row):
    return tuple(row[x] for x in INITIAL)


def verify_inputs(source):
    manifest=decode(read(HERE/"Computed.json",source))
    lock=decode(read(HERE/"Freeze.json",FREEZE))
    require(manifest["freeze"]==FREEZE==sha(sealed()))
    require(decode(read(HERE/"Release.json",manifest["release"]))==
            dict(freeze=FREEZE,manifest=manifest["manifest"]))
    files={}
    for label,proof in manifest["files"].items():
        raw=read(HERE/label,proof)
        files[label]=decode(raw) if label.endswith(".json") else list(csv.DictReader(StringIO(raw.decode())))
    require(files["Coverage.json"]["manifest"]==manifest["manifest"])
    require(files["Coverage.json"]["raw_symbol_hours"]==20496)
    require(files["Coverage.json"]["missing"]==0)
    require(files["Coverage.json"]["review_slots"]==488)
    require(len(files["Calendars.json"]["calendars"])==24)
    require(files["Calendars.json"]["controls"]["majors/extension"]["left"]==LEFT)
    require(files["Calendars.json"]["controls"]["majors/extension"]["right"]==RIGHT)
    require(sha(old.table(files["Scores.csv"][:12]))==lock["proof"]["JulyScores.csv"])
    return manifest,files


def check_schedule(files):
    plans=files["Choices.json"][GROUP+"/"+EXTENSION]
    scores=files["Scores.csv"]
    table=files["Choices.csv"]
    require(len(table)==len(plans)==4 and len(scores)==48)
    require(tuple(plans)==MONTHS and plans[LEFT]==10)
    for m,row in zip(MONTHS,table):
        history=[s for s in scores if s["month"]==m]
        require(len(history)==12 and row["month"]==m)
        admissible=[s for s in history if s["score"] and int(s["score"])>0]
        best=min(admissible,key=lambda s:(-int(s["score"]),int(s["role"])),default=None)
        require(plans[m]==int(row["role"])==(int(best["role"]) if best else 0))
        require(row["prior_chosen_net"]==("" if not best else best["score"]))
        for s in history:
            require(s["source_phase"]==("later" if m==LEFT else "extension"))
            require(s["prior_month"]==shift(m,-1))
            require(not s["latest_known"] or int(s["latest_known"])<stamp(m))
            require(row[f"prior_net_{int(s['role']):02}"]==s["score"])
        require(int(row["reviews"])==sum(int(row[x]) for x in ("purchases","idle","busy","halted")))
        require(int(row["opening_settled"])+int(row["net"])==int(row["ending_settled"]))
        require(int(row["gross"])-int(row["costs"])==int(row["net"]))
    require(sum(int(r["reviews"]) for r in table)==488)


def check_accounts(files):
    summaries={keys(a):a for a in files["Accounts.json"]}
    require(len(summaries)==18)
    ordered = files["Positions.csv"]
    require(len(files["Reviews.csv"])==8784 and len(files["Months.csv"])==72)
    require(len(files["Concentration.csv"])==18)
    for key,a in summaries.items():
        orders=[r for r in ordered if keys(r)==key]
        visits=[r for r in files["Reviews.csv"] if keys(r)==key]
        require(len(visits)==488 and a["complete"] and len(orders)==a["purchases"]==a["sales"])
        require([int(v["decision"]) for v in visits]==list(range(stamp(LEFT),stamp(RIGHT),6*HOUR)))
        require([int(v["decision"]) for v in visits if v["action"]=="bought"]==[int(r["decision"]) for r in orders])
        principal=8*DOLLAR
        through=0
        for t in orders:
            decision,entry,sale=map(int,(t["decision"],t["entry"],t["observed"]))
            require(through<decision<entry<=sale<stamp(RIGHT) and entry-decision==HOUR)
            require(int(t["settled_before"])==principal)
            expected=620_000 if key[1]=="Flat" else (775*principal//100_000_000)*10_000
            require(int(t["stake"])==expected>=420000)
            require(expected+2*int(t["fee"])<=principal//10)
            require(int(t["debit"])==int(t["stake"])+int(t["fee"]))
            require(int(t["receipt"])==int(t["credit"])-int(t["fee"]))
            require(int(t["net"])==int(t["receipt"])-int(t["debit"])==int(t["gross"])-int(t["fees"]))
            principal+=int(t["net"])
            require(int(t["settled_after"])==principal)
            through=sale
        require(a["final"]==principal==8*DOLLAR+a["net"]==8*DOLLAR+a["closed_credits"]-a["paid"])
        require(a["gross"]-a["fees"]==a["net"]==sum(a["per_asset"].values()))
        require([r["month"] for r in a["months"]]==list(MONTHS))
        for r in a["months"]:
            label=r["month"]
            openings=[o for o in orders if datestr(o["entry"])==label]
            closings=[o for o in orders if datestr(o["observed"])==label]
            require(len(openings)==r["purchases"] and len(closings)==r["sales"])
            require(sum(int(o["net"]) for o in closings)==r["net"])
            require(sum(int(o["debit"]) for o in openings)==r["debits"])
            require(sum(int(o["receipt"]) for o in closings)==r["receipts"])
            require(r["opening_settled"]+r["net"]==r["ending_settled"])
    gates=files["Tests.json"]
    for case in ("standard","lower","stress"):
        k="majors/extension/"+case
        growth=summaries["Monthly","Growth",case]
        flat=summaries["Monthly","Flat",case]
        always=summaries["Role11","Flat",case]
        during=summaries["Matched11","Flat",case]
        components=files["Attribution.json"][k]["bridge"]
        require(components==dict(timing=during["net"]-always["net"],roles=flat["net"]-during["net"],
                                 sizing=growth["net"]-flat["net"],total=growth["net"]-always["net"]))
        require(("sales" in gates["tested"][k]["failed"])==(growth["sales"]<100))
    return len(ordered)


def summary(source):
    manifest,files=verify_inputs(source)
    check_schedule(files)
    n=check_accounts(files)
    return dict(computed=source,freeze=FREEZE,manifest=manifest["manifest"],method=sha(read(Path(__file__).resolve())),
                accounts=18,choices=4,role_months=48,review_rows=8784,account_months=72,
                purchases=n,closures=n,raw_symbol_hours=20496,role11_signal=manifest["files"]["Role11Calendar.json"],
                verdict=files["Tests.json"]["passed"])


if __name__=="__main__":
    old.runtime()
    require(len(sys.argv)==2)
    print(save("Checks.json",encoded(summary(sys.argv[1]))))
