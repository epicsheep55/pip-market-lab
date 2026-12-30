"""Post-replay independent receipt comparison plus the operator's timing-only supplement."""
from collections import Counter,defaultdict
from datetime import datetime,UTC
from pathlib import Path
import csv
from zipfile import ZipFile
from seal import HERE,A,B,WORK,OUT,digest,read,rows,check,verify,canon
from hours import MS,FOCUS

REVIEW=HERE/"review"/"v2"
LEAD="0b7165469c41086f478777d424eafd9aaf81ea0c7f56ec74cf83eb941d1a1eb7"
SECOND="f636d186bd513d403e1b8d1a7751e9b29d660f49fa2ff1e31709672052138fb3"
PLAN="7341436cb51934faae734b9d82386b1fa9ad0750006e41106fbc81f244ed153a"
ZERO="220a62a79bf71eb2f5f64318f6e89f12c71c22ebf4ca921cf9128050e6fe510b"
TRANSLATE={"no_raw":"no_raw_interval","partial":"truncated","shifted_intersects":"shift_intersects","active":"valid"}
def rename(s):return TRANSLATE.get(s,s)

def compare():
    check(digest(OUT/"Receipt.json")==LEAD and digest(REVIEW/"Independent.json")==SECOND and digest(REVIEW/"ZeroRows.csv")==ZERO,"receipts")
    check(digest(HERE/"Supplement.md")==PLAN,"supplement")
    lead=read(OUT/"Receipt.json")["verified"]
    other=read(REVIEW/"Independent.json")
    check(verify()==lead["code_seal"] and digest(REVIEW/"Frozen.json")==other["seal"],"seals")
    for name,r in lead["files"].items():
        p=OUT/(name+".csv")
        check(digest(p)==r["sha256"] and sum(1 for _ in rows(p))==r["rows"],"lead output",name)
    for name,pin in other["outputs"].items():check(digest(REVIEW/name)==pin,"review output",name)
    reject={(r["group"],r["symbol"],r["start_ms"],r["close_ms"]):r["reason"] for r in rows(OUT/"rejected.csv")}
    compare={(r["group"],r["symbol"],r["open_ms"],r["close_ms"]):rename(r["reason"]) for r in rows(REVIEW/"Rejected.csv")}
    check(reject==compare and len(reject)==lead["files"]["rejected"]["rows"],"rejection ID or cause")
    zeros={(r["group"],r["symbol"],r["start_ms"],r["close_ms"]) for r in rows(OUT/"rejected.csv") if r["trades"]=="0"}
    other_zeros={(r["group"],r["symbol"],r["open_ms"],r["close_ms"]) for r in rows(REVIEW/"ZeroRows.csv")
                 if r["zero_trades"]==r["zero_base"]==r["zero_quote"]=="1"}
    check(zeros==other_zeros and len(zeros)==sum(g["raw_rows"]["zero_count_all_records"] for g in lead["groups"].values()),"zero overlaps")
    clock={(r["group"],r["utc"]):(r["classification"],r["support"],r["affected"],[t.split("=")[1] for t in r["causes"].split("|")])
           for r in rows(OUT/"hours.csv")}
    second_clock={(r["group"],r["time"]):(r["category"],r["members"],r["absent"],[rename(t) for t in r["reasons"].split("|")])
           for r in rows(REVIEW/"Holes.csv")}
    check(clock==second_clock and len(clock)==lead["files"]["hours"]["rows"],"hour memberships")
    blocks=list(rows(OUT/"blocked.csv"))
    pos=Counter((r["group"],r["symbol"],r["entry_utc"],r["gap_utc"],r["due_utc"],r["classification"],r["reason"],r["due_inside_gap"])
                for r in blocks)
    sec={(r["group"],r["symbol"],r["entry"],r["first_gap"],r["due"],r["class"],rename(r["reason"]),r["due_in_same_run"]):int(r["scenarios"])
         for r in rows(REVIEW/"Positions.csv")}
    check(dict(pos)==sec,"blocked positions")
    fields={"cases":"cases","priced_sale_rows":"priced_sales","distinct_sales":"sale_spans","missed_entry_attempts":"entry_skips",
            "blocked_rows":"blocked","blocked_during_hold":"missing_held","scheduled_expiry_inside_same_hole":"due_within_same_gap",
            "distinct_gap_hours":"blocked_hours","distinct_symbol_gap_hours":"blocked_symbols_hours","distinct_positions":"blocked_spans",
            "common":"class_common","shared":"class_shared"}
    for key,g in lead["groups"].items():
        independent=other["archives"][key]
        for i,j in (("source_records","supplied"),("valid","active"),("truncated","partial"),("overlap","overlap"),
                    ("reversed","reversed"),("shifted","shifted"),("zero_count_all_records","zero_count_rows")):
            check(g["raw_rows"].get(i,0)==independent["records"].get(j,0),"overall rows",key,i)
        for title,short in (("archive","archive"),("evaluation","test")):
            primary=g["coverage"][title]
            facts=primary["totals"]
            stats=independent[short]
            check(primary["asset_slots_by_reason"]=={rename(s):v for s,v in stats["states"].items()},"slot reasons")
            check(primary["inside_support_by_reason"]=={rename(s):v for s,v in stats["supported_reasons"].items()},"missing reasons")
            for cause in ("common","shared","thin","isolated","clear"):
                check(facts[cause]==stats["utc_hours"]["3"].get(cause,0),"support classes",key,cause)
            check(facts["common_min4"]==stats["utc_hours"]["4"].get("common",0) and
                  facts["common_seven"]==stats["utc_hours"]["7"].get("common",0),"thresholds")
            check(facts["common_no_intersection"]==stats["common_no_intersecting_interval"]["3"] and
                  facts["common_no_record"]==stats["common_no_record"]["3"],"record distinction")
            episodes=[(r["first_utc"],int(r["hours"])) for r in rows(OUT/"episodes.csv") if r["scope"]==title and r["group"]==key and r["classification"]=="common"]
            check(episodes==[(a,n) for a,_,n in stats["common_runs"]],"episodes")
        for ours,theirs in (("all_repetitions","all"),("continuous_all","full"),("standard_non_omitted","base"),("standard_full","primary")):
            z=g["impact"]["summary"][ours]
            k=other["portfolios"][key+"-"+theirs]
            check(all(z[i]==k.get(j,0) for i,j in fields.items()),"scenario totals",key,ours)
    for r in other["primary_passive"]:
        got=lead["groups"][r["group"]]["impact"]["passive"][r["reference"]]
        check(all(r[k]==got[k] for k in ("entry","exit","symbol","first_gap")) and r["missing"]==got["missing_hours"],"passive")
    return dict(rejected_rows=len(reject),zero_field_overlap=len(zeros),affected_utc_hours=len(clock),distinct_positions=len(pos),
                position_repetitions=sum(pos.values()),combined=other["portfolios"]["combined-all"],
                standard_base=other["portfolios"]["combined-base"],continuous=other["portfolios"]["combined-full"])


def postgap():
    sources={(r["group"],r["month"],r["symbol"]):r for r in rows(OUT/"sources.csv")}
    legacy={Path(r["path"]).name:WORK/r["path"] for r in rows(B/"sources.csv")}
    cache={}
    def rawclock(group,symbol,t):
        ym=t[:7]
        name=f"{symbol}-1h-{ym}.zip"
        s=sources[group,ym,symbol]
        if name not in cache:
            p=A/"archive"/name if group=="earlier" else legacy[name]
            check(digest(p)==s["sha256"] and digest(p.with_suffix(".zip.CHECKSUM"))==s["checksum_sha256"],"clock hash")
            with ZipFile(p) as z:
                with z.open(z.namelist()[0]) as f:
                    cache[name]={int(v[0]):(int(v[6]),int(v[8])) for v in (line.split(b",") for line in f)}
        start=int(datetime.fromisoformat(t).timestamp())*1000
        if start not in cache[name]:return None
        end,prints=cache[name][start]
        check(end+1-start==MS and prints>0,"clock is not a full labeled hour")
        return dict(bucket_start=t,close_inclusive_ms=end,trade_count=prints,first_trade_time_available=False)
    next_buckets=[]
    for r in rows(OUT/"focus.csv"):
        if r["location"]!="after" or r["support"]=="0":continue
        clock=rawclock(r["group"],r["symbol"],r["utc"])
        check(clock and int(r["exact_open_trades"])==clock["trade_count"],"following hour")
        next_buckets.append(dict(group=r["group"],symbol=r["symbol"],**clock))
    pools=defaultdict(Counter)
    due=Counter()
    for r in rows(OUT/"blocked.csv"):
        if r["window"]!="full":continue
        group,symbol,entry,gap,until,deadline=(r[k] for k in ("group","symbol","entry_utc","gap_utc","missing_until_exclusive","due_utc"))
        exists=rawclock(group,symbol,deadline) is not None
        check(exists==(deadline>=until),"nominal due observation")
        pool=pools[group,symbol,entry,gap,until,deadline,exists]
        pool["all"]+=1
        pool[r["rule"]]+=1
        pool["omitted"]+=int(bool(r["omitted"]))
        pool["non_omitted"]+=int(not r["omitted"])
        pool["non_omitted_renew"]+=int(not r["omitted"] and r["rule"]=="renew")
        pool["standard_non_omitted"]+=int(not r["omitted"] and r["scenario"]=="standard")
        due["before_next_bucket" if deadline<until else "at_next_bucket" if deadline==until else "later"]+=1
    details=[dict(group=g,symbol=s,entry=a,first_missing=t,next_bucket=b,scheduled_exit=e,scheduled_row_exists=known,
                  counts=dict(counts)) for (g,s,a,t,b,e,known),counts in sorted(pools.items())]
    return dict(scope="Timing only. No execution inferred from an hourly label.",cases=sum(due.values()),timing=dict(due),
             positions=details,reopening_candidates=next_buckets)


if __name__=="__main__":
    summary=dict(protocol_supplement=PLAN,primary=LEAD,independent=SECOND,zero_record_check=ZERO,
                 code=digest(Path(__file__)),match=compare(),post_gap=postgap())
    p=HERE/"Checks.json"
    if not p.exists():
        with p.open("xb") as f:f.write(canon(summary))
    check(p.read_bytes()==canon(summary),"check receipt")
    print("Verified",digest(p))
