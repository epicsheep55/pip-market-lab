"""Verify labels and chronology against the two independent data-only receipts."""
import csv
import json
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
import check as a

ARCHIVE="b1d2d4f43a7b940d67ae5b959111a124f6b049199acd387e089683b0a54b7de1"
PREPARED="bf6a813f3403816fa60239769d1aa15d241f4511b95a11e8949bd8540171063b"
check=a.check
here=a.HERE
results=here/"prepared"


def read_pinned(path,digest,cap=16000000):
    raw=a.checked(path,cap)
    check(a.digest(raw)==digest,"pinned identity",path.name)
    return raw


def utc_ns(ns):
    return datetime.fromtimestamp(ns//10**9,timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")+f".{ns%10**9:09d}Z"


def rows(name):
    with (results/name).open(encoding="ascii",newline="") as stream:
        yield from csv.DictReader(stream)


def review():
    orig=a.original()
    amended=a.sealed()
    for file,h in orig["design"]["files"].items():read_pinned(a.LAB/"fresh"/file,h)
    labels=amended["design"]["arms"]
    expected=["Momentum","Buy a dip","Breakout","Taker flow","Established assets","Unusual activity",
              "Technical trend","Market sentiment","Mean reversion","Long hold","Adaptive mix","Quiet to active",
              "Trend with a cash option","First pullback","Confirmed demand"]
    check(labels==expected and amended["design"]["holds"]==[24,12,24,12,48,12,24,24,12,96,24,24,96,24,24],"label order")
    files=a.load(read_pinned(a.FRESH/"Archives.json",ARCHIVE))
    proof=a.load(read_pinned(a.FRESH/"Prepared.json",PREPARED))
    check(proof["archive"]==ARCHIVE and proof["pin"]==files["pin"]==a.PIN,"input chain")
    clock=a.load(a.checked(here/"clock"/"receipt.json",64000))
    prepared=a.load(a.checked(results/"receipt.json",64000))
    for doc,folder in ((clock,here/"clock"),(prepared,results)):
        check(doc["inputs"]["inventory"]==ARCHIVE and doc["inputs"]["amendment"]==a.PIN and doc["inputs"]["original"]==a.ORIGINAL,"pins")
        read_pinned(Path(a.__file__),doc["source_code"])
        for file,h in doc["outputs"].items():read_pinned(folder/file,h)
    check(prepared["inputs"]["prepared"]==PREPARED,"prepared reports")
    check(clock["outputs"]["clock_gaps.csv"]==prepared["outputs"]["unavailable.csv"] and
          clock["outputs"]["omitted_clocks.csv"]==prepared["outputs"]["omitted_records.csv"],"chronology vs activity")
    check(prepared["inputs"]["independent_binary"]==proof["binary"],"hourly rebuild")
    check(prepared["coverage"]=={k:proof[k] for k in prepared["coverage"]},"coverage report")
    prices=read_pinned(a.FRESH/"hours.bin",proof["binary"])
    features=read_pinned(a.FRESH/"available.jsonl",proof["features"])
    check(len(prices)==a.BAR.size*len(a.SYMBOLS)*a.END,"tape length")
    original=files["files"][:9]
    fresh=files["files"][10:]
    reused=files["files"][9]
    check(reused["source"]=="diagnostic clock check" and reused["meta"]["sha256"]==a.DIAGNOSTIC,"diagnostic identity")
    for part,start,stop in ((original,orig["utc_ns"],amended["utc_ns"]),(fresh,files["start"],files["end"])):
        cursor=start
        for item in part:
            check(cursor<=item["start_ns"]<=item["end_ns"]<=stop,"acquisition order")
            cursor=item["end_ns"]
    check(files["start"]>=amended["utc_ns"],"freeze before acquisition")
    required=sum(1 if item.get("file")=="checksum" else 2 for item in fresh)
    check(files["requests"]==required,"unexpected extra requests")
    elapsed=(files["end"]-files["start"])/10**9
    check(elapsed>=1.65*(required-1),"duration too short")
    time_info=dict(first_protocol=utc_ns(orig["utc_ns"]),first_batch_first_start=utc_ns(original[0]["start_ns"]),
                   first_batch_last_end=utc_ns(original[-1]["end_ns"]),first_batch_records=len(original),
                   diagnostic_clock_read_own_timestamp_supplied="start_ns" in reused,amendment=utc_ns(amended["utc_ns"]),
                   second_batch_start=utc_ns(files["start"]),second_batch_end=utc_ns(files["end"]),new_records=len(fresh),
                   new_verified=sum(r["status"]=="verified" for r in fresh),new_requests=files["requests"],
                   measured_seconds=elapsed,minimum_aggregate_seconds=round(1.65*(required-1),2),
                   individual_http_start_times_verified=False)
    hist=Counter()
    counts=Counter()
    hours=Counter()
    supplied=Counter()
    valid=Counter()
    for row in rows("inventory.csv"):
        sym=row["symbol"]
        kind=row["availability"]
        counts[kind]+=1
        hours[kind]+=int(row["hours"])
        if kind=="available":
            hist[sym]+=1
            supplied[sym]+=int(row["supplied"])
            valid[sym]+=int(row["kept"])
    check(sum(hours.values())==a.END*7 and sum(valid.values())==clock["full_clock_hours"],"hour partition")
    sources=dict(archives_by_status=dict(counts),slots_by_status=dict(hours),supplied_records=sum(supplied.values()),
                 kept_records=sum(valid.values()),missing_slots_in_verified_archives=hours["available"]-sum(valid.values()),
                 total_slots=sum(hours.values()),unavailable_slots=sum(hours.values())-sum(valid.values()))
    overlap=[r for r in rows("omitted_records.csv") if r["reason"]=="overlap"]
    check(len(overlap)==6 and {r["symbol"] for r in overlap}=={"BTCUSDT","LTCUSDT","ETHUSDT"},"overlap count")
    overlaps={}
    for first,second in zip(overlap[::2],overlap[1::2]):
        check(first["symbol"]==second["symbol"],"symbol pairing")
        start=int(second["open_ms"])
        milliseconds=1+int(first["close_ms"])-start
        check(milliseconds==1000 and start%a.MS==0 and int(first["open_ms"])%a.MS!=0,"overlap structure")
        overlaps[first["symbol"]]=dict(full_open_utc=utc_ns(start*1000000),milliseconds=milliseconds)
    zero=bytes(a.BAR.size)
    by_asset={}
    for asset,sym in enumerate(a.SYMBOLS):
        ready=bytearray(a.END)
        for i in range(a.END):
            pos=(asset*a.END+i)*a.BAR.size
            v=prices[pos:pos+a.BAR.size]
            ready[i]=int(v!=zero)
            check(v==zero or a.BAR.unpack(v)[0]>0,"nonzero missing record")
        check(sum(ready)==valid[sym]==proof["rows"][sym],"valid hours")
        j=ready.find(b"\1")
        k=ready.rfind(b"\1")
        by_asset[sym]=dict(verified_months=hist[sym],raw=supplied[sym],kept=valid[sym],
                           first_hour=a.utc(j) if j!=-1 else None,last_hour=a.utc(k) if k!=-1 else None,
                           complete_prior_histories=proof["complete_history"].get(sym,0))
    source=a.load(read_pinned(a.LAB/"teams"/"mood"/"alternative-me-fng.json",a.INDEX))
    stamps=[int(r["timestamp"]) for r in source["data"] if a.START<=int(r["timestamp"])<a.START+a.END*3600]
    check(len(stamps)==len(set(stamps)) and all(t%86400==0 for t in stamps),"stored UTC dates")
    observations={datetime.fromtimestamp(t,timezone.utc).date().isoformat() for t in stamps}
    present=Counter()
    comparison_dates=set()
    first=None
    n_labels=n_values=0
    empty=Counter()
    for raw,r,i in zip(features.splitlines(),rows("decisions.csv"),a.DECISIONS,strict=True):
        rec=json.loads(raw)
        check(type(rec) is list and len(rec)==4 and type(rec[0]) is int and rec[0]==i,"decision shape")
        check(rec[1] is None or type(rec[1]) is int,"prior index value")
        check(type(rec[2]) is list and type(rec[3]) is list and len(rec[2])==len(rec[3])==7,"feature or flags")
        check(all(type(v) is bool for v in rec[3]),"boolean flag type")
        check(r["decision_utc"]==a.utc(i) and r["history_first_open"]==a.utc(i-168)
              and r["history_last_open"]==a.utc(i-1),"history boundaries")
        for sym,v,flag in zip(a.SYMBOLS,rec[2],rec[3]):
            check(int(r[sym])==int(v is not None),"feature mask")
            if v is None:
                check(flag is False,"unsupported flag")
                empty[sym]+=1
            else:
                check(len(v)==15,"field count")
                n_values+=15
            n_labels+=1
        n=sum(x is not None for x in rec[2])
        check(n==int(r["eligible_assets"]) and int(n>=4)==int(r["four_histories"]),"decision coverage labels")
        present[n]+=1
        if first is None and n>=4:first=r["decision_utc"]
        comparison_dates.add(r["prior_utc_date"])
        check((rec[1] is not None)==(r["prior_utc_date"] in observations),"index calendar")
    check(sum(n for k,n in present.items() if k>=4)==proof["full"],"four-market number")
    check(n_labels==len(a.DECISIONS)*7 and sum(empty.values())+n_values//15==n_labels,"history count")
    check(len(observations)==proof["index_days"],"stored index count")
    cov=dict(reviews_by_eligible_market_count=dict(sorted(present.items())),first_four_market_utc=first,
             four_market_count=proof["full"],four_market_percent=100*proof["full"]/proof["dates"],
             qualifying_months=proof["eligible"],below_threshold=[m for m,(x,y) in proof["months"].items() if x*10<y*7],
             stored_index_days=len(observations),stored_but_unused=sorted(observations-comparison_dates),
             used_index_days=len(observations&comparison_dates),missing_prior_dates=sorted(comparison_dates-observations),
             history_masks=n_labels,absent_histories=sum(empty.values()),nonempty_histories=n_values//15,
             numeric_inputs=n_values,boolean_flags=n_labels,fully_covered_reviews=present[7])
    windows={}
    held=Counter()
    for row in rows("intervals.csv"):
        kind=row["kind"]
        group=row["window"]
        held[group,kind]+=int(row["opportunities"])
    for (group,kind),n in sorted(held.items()):windows.setdefault(group,{})[kind]=n
    for group,summary in windows.items():
        check(sum(summary.values())==sum(n*k for k,n in present.items() if k>=4)*8,"hypothetical windows")
    monthly_btc=[r["span"] for r in rows("bitcoin.csv") if len(r["span"])==7 and r["entry_delay"]=="1" and r["all_prices"]=="False"]
    return dict(stage="PIP-36 data integrity only",status="pass",strategy_results_opened=False,
                code_sha256=a.digest(Path(__file__).read_bytes()),source_hashes={**prepared["inputs"],"prepared_inputs":proof["features"]},
                receipts={d:a.digest((here/d/"receipt.json").read_bytes()) for d in ("clock","prepared")},
                acquisition=time_info,source_counts=sources,clock_drops=clock["skipped_records"],overlaps=overlaps,
                by_asset=by_asset,coverage=cov,hypothetical_windows=windows,btc_incomplete_months=monthly_btc,
                btc_primary=prepared["bitcoin_whole_period"],labels=labels)


if __name__=="__main__":
    out=review()
    body=(json.dumps(out,indent=2)+"\n").encode("ascii")
    (here/"evidence.json").write_bytes(body)
    print("Data-only checks passed",a.digest(body))
