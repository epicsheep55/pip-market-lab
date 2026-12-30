"""Private aggregate audit of the preselected hour. No depth reconstruction or new data."""
from collections import defaultdict
import csv
from datetime import datetime
from decimal import Decimal as D, ROUND_DOWN
from hashlib import sha256
import json
from pathlib import Path
import sys
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

HERE = Path(__file__).resolve().parent
SPOT = HERE.parents[1]/"spot"
SOURCE = SPOT.parent/"source"
assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated
assert pa.__version__=="27.0.0" and np.__version__=="2.6.0" and Path.cwd()==SPOT
sys.path.insert(0,str(SPOT))
import archive
sys.path.pop(0)
sha = lambda path: sha256(path.read_bytes()).hexdigest()
assert sha(SOURCE/"Stop.json")=="9ca897edd499a5a5a8e80a92f97c8b5ba1bf2da629e06fcd200dba1dcd734ccc"
ref = json.loads((SOURCE/"Stop.json").read_bytes())
hour = ref["hour"]["binance"]
assert hour["trigger"]=="2025-10-10T21:00Z" and D(hour["units"])==D("0.0035")
level = D("150.37945")
assert D(hour["adjusted"])*D(".85")==level==D(hour["stop"])
assert (level*D(".999")).quantize(D(".001"),rounding=ROUND_DOWN)==D(hour["modeled_price"])==D("150.229")


def book():
    rec = json.loads((SPOT/"zstd-orderbook.json").read_bytes())
    assert rec["path"]=="binance_spot/2025-10-10/21/ZECUSDT_orderbook.parquet"
    assert rec["plan"]==sha(SPOT/"Compression.md")
    assert rec["sha"]=="e6d9068572060d0679b54f45a9c2639e13bd0d9f88647871fbfdb6025d02ca42"
    t = archive.confirm("orderbook").read(use_threads=False)
    assert len(t)==rec["rows"] and t.column_names==rec["columns"]
    for col in ("symbol","side","event_type","event_time","received_time",
                "first_update_id","final_update_id","price","quantity"):
        assert t[col].null_count==0
    assert pc.unique(t["symbol"]).to_pylist()==["ZECUSDT"]
    assert set(pc.unique(t["side"]).to_pylist())=={"bid","ask"}
    # Hard stop for depth. Remaining work is only a message-integrity audit.
    assert pc.unique(t["event_type"]).to_pylist()==["update"]
    assert t["last_update_id"].null_count==t["transaction_time"].null_count==len(t)
    first, last, event, received = [t[k].to_numpy() for k in
        ("first_update_id","final_update_id","event_time","received_time")]
    cuts = np.flatnonzero(np.diff(first))+1
    for x in (last,event,received):
        assert np.array_equal(cuts,np.flatnonzero(np.diff(x))+1)
    starts = np.r_[0,cuts]
    assert np.all(last>=first) and np.all(first[cuts]==last[starts[:-1]]+1)
    assert all(np.all(np.diff(x[starts])>0) for x in (event,received,first,last))
    assert np.all(received>=event*10**6)
    # Normalize decimal strings so that differently padded prices cannot hide duplicates.
    price = pc.cast(t["price"],pa.decimal128(30,12)).combine_chunks()
    assert pc.min(price).as_py()>0 and pc.min(pc.cast(t["quantity"],pa.decimal128(30,12))).as_py()>=0
    encoded = pc.dictionary_encode(price)
    msg = np.cumsum(np.r_[True,np.diff(first)!=0])
    side = pc.equal(t["side"],"bid").to_numpy()
    key = (msg*2+side)*len(encoded.dictionary)+encoded.indices.to_numpy()
    assert len(np.unique(key))==len(t)
    start = int(datetime.fromisoformat(hour["trigger"]).timestamp())
    assert np.all((received>=start*10**9)&(received<(start+3600)*10**9))
    assert np.all(event<(start+3600)*1000)
    return dict(rows=len(t),messages=len(starts),adjacent_ranges_checked=len(cuts),
                gaps=0,overlaps=0,duplicate_side_prices_within_message=0,
                exchange_messages_before_hour=int(np.sum(event[starts]<start*1000)),
                exchange_rows_before_hour=int(np.sum(event<start*1000)),
                receipts_outside_hour=0, snapshots=0, depth_comparisons_verified=0, planned=2)


def episode():
    assert sha(SOURCE/"Sales.csv")==ref["ledger"]
    by = defaultdict(list)
    with (SOURCE/"Sales.csv").open(newline="",encoding="ascii") as f:
        for row in csv.DictReader(f):
            if (row["signal"]==row["execution"] and row["window"]=="full" and row["micro"]=="0"):
                by[row["signal"],row["mode"]].append(row)
    start, end = "2025-10-08T18:00Z","2025-10-12T19:00Z"
    def net(row):
        amount = D(row["credit"])-D(row["debit"])
        assert amount==D(row["net"])
        return amount
    summary = {}
    for venue in ("binance","kucoin"):
        clipped, whole, counts = {}, {}, {}
        for mode in ("daily","continuation"):
            rows = by[venue,mode]
            assert max(x["exit"] for x in rows if x["decision"]<start)<start
            assert min((x["decision"],x["symbol"]) for x in rows if x["decision"]>end)==("2025-10-15T06:00Z","ZEC")
            sample = sorted((x for x in rows if start<=x["decision"]<=end),key=lambda x:x["decision"])
            assert all(x["symbol"]=="ZEC" and x["exit"]<=end for x in sample)
            initial = sample[0]
            assert initial["decision"]==start and initial["entry"]=="2025-10-08T19:00Z"
            if mode=="continuation":
                target = ref["hour"][venue]
                assert initial["reason"]==target["how"] and initial["exit"]==target["exit"]
                opening = net(initial)
                for col,other in (("buy","adjusted"),("sell","modeled_price"),("units","units"),("net","gain")):
                    assert D(initial[col])==D(target[other])
            clipped[mode] = sum(map(net,sample))
            whole[mode] = sum(map(net,rows))
            counts[mode] = len(sample)
        effect = clipped["continuation"]-clipped["daily"]
        full = whole["continuation"]-whole["daily"]
        assert effect==D(ref["episode"][venue]["effect"]) and full==D(ref["episode"][venue]["full_change"])
        summary[venue] = dict(counts=counts,net=clipped,first=opening,effect=effect,full=full)
    swing,total = [summary["kucoin"][k]-summary["binance"][k] for k in ("effect","full")]
    assert swing==D(ref["swing"]) and total==D(ref["total"]) and swing*100/total==D(ref["share_pct"])
    k,b = summary["kucoin"],summary["binance"]
    first = k["first"]-b["first"]
    followup = k["net"]["continuation"]-b["net"]["continuation"]-first
    daily = k["net"]["daily"]-b["net"]["daily"]
    assert first+followup-daily==swing
    return dict(venues=summary,first=first,followup=followup,daily_difference=daily,
                swing=swing,full_difference=total,share_percent=swing*100/total)


if __name__=="__main__":
    out = dict(book=book(),simulation=episode(),unseen=0)
    print(json.dumps(out,default=str,indent=2))
