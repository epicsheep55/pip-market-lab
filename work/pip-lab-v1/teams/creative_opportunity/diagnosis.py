"""Post-score attribution. No changed strategies or simulated fills."""
from collections import Counter
import csv
from datetime import datetime
from fractions import Fraction as Q
import json
import math
import struct
from study import HERE, LAB, digest, write, json_bytes, encode_table, seal

def read(name):
    with (HERE/name).open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))

def ts(utc):
    return int(datetime.fromisoformat(utc).timestamp()) if utc else ""

def label(r):
    return r["group"], r.get("window",r.get("period")), r["cost"], r.get("arm",r.get("side")), int(r["decision"]) if "decision" in r else ts(r["review"])

def examine():
    lead = json.loads((HERE/"Receipt.json").read_bytes())
    independent = json.loads((HERE/"verify/After.json").read_bytes())
    assert seal("score") == lead["seal"]
    assert all(digest(HERE/name) == sha for name,sha in lead["output"].items())
    assert digest(HERE/"verify/Before.json") == independent["before"]
    assert all(digest(HERE/"verify"/name) == evidence["sha"] for name,evidence in independent["files"].items())
    records = read("Orders.csv")
    events = read("verify/events.csv")
    source = {label(r):r for r in events}
    orders = {label(r):r for r in records}
    assert len(source) == len(events) == len(records) == len(orders) and set(source) == set(orders)
    for key,v in source.items():
        row = orders[key]
        for f,g in [("symbol","symbol"),("paid","paid"),("gross","gross"),("net","net"),("friction","friction"),
                    ("cash_left","cash_after"),("buy","buy_price"),("sale","sell_price"),("recovered","credited")]:
            assert row[f] == v[g],(key,f)
        for f,g in [("entry","entry"),("due","due"),("sold","exit")]:
            assert str(ts(row[f])) == v[g]
        assert row["status"] == {"due":"timed","stop":"stop","too_poor":"unaffordable"}[v["status"]]
    checks = {}
    trace = []
    for group in ("majors","solana"):
        meta = json.loads((LAB/f"inputs/{group}.json").read_bytes())
        tape = (LAB/f"inputs/{group}.bin").read_bytes()
        def close(s,hour):
            idx = meta["symbols"].index(s)*meta["hours"]+(hour-meta["start"])//3600
            value = struct.unpack_from("<d",tape,idx*56+24)[0]
            assert value>0
            return Q(str(value))
        tallies = Counter()
        for r in read("Reviews.csv"):
            if (r["window"],r["group"],r["state"]) != ("full",group,"signal"):
                continue
            d = ts(r["review"])
            a,b = (orders[group,"full","standard",side,d] for side in ("laggard","peer"))
            assert r["laggard"] == a["symbol"] and r["peer"] == b["symbol"]
            assert a["entry"] == b["entry"] and a["net"] and b["net"]
            prior = close(a["symbol"],d-25*3600)/close(b["symbol"],d-25*3600)
            at_signal = close(a["symbol"],d-3600)/close(b["symbol"],d-3600)
            at_entry = Q(a["buy"])/Q(b["buy"])
            fee_room = lambda rel: math.floor(620000*prior/rel*Q(995,1000)**2)>632400
            assert fee_room(at_signal) and abs(float(prior/at_signal)-float(r["catchup"]))<1e-12
            tallies["paired"] += 1
            ample = fee_room(at_entry)
            tallies["no_longer_clears_at_entry"] += int(not ample)
            tallies["net_when_no_longer_clears"] += int(a["net"]) if not ample else 0
            if a["symbol"] != r["worst"]:
                tallies["other_name"] += 1
                tallies["other_name_net"] += int(a["net"])
                tallies["other_name_minus_peer"] += int(a["net"])-int(b["net"])
            both_timed = a["status"] == b["status"] == "timed"
            if both_timed:
                assert a["sold"] == b["sold"]
                at_sale = Q(a["sale"])/Q(b["sale"])
                recovered = at_sale >= prior
                tallies["both_scheduled"] += 1
                tallies["ratio_recovered"] += int(recovered)
                tallies["ratio_recovered_but_lost"] += int(recovered and int(a["net"])<0)
                tallies["ratio_recovered_but_price_fell"] += int(recovered and int(a["gross"])<0)
            else:
                recovered = at_sale = None
            trace.append(dict(group=group,entry=a["entry"],laggard=a["symbol"],peer=b["symbol"],
                              hypothetical_catchup_at_signal=float(prior/at_signal)-1, hypothetical_catchup_at_buy=float(prior/at_entry)-1,
                              still_clears_stress=ample,both_timed=both_timed,
                              ratio_vs_prior_at_sale=float(at_sale/prior)-1 if both_timed else None,
                              recovered=recovered, gross=int(a["gross"]), net=int(a["net"]), peer_net=int(b["net"])))
        attr = json.loads((HERE/"verify/Attribution.json").read_bytes())[group]["daily_worst"]
        assert (tallies["other_name"],tallies["other_name_net"],tallies["other_name_minus_peer"]) == (
            attr["picked_other_calls"],attr["picked_other_net"],attr["picked_other_over_peer"])
        checks[group] = tallies
    return dict(active_rows_matched=len(orders), standard_histories=checks,
                diagnosis_code=digest(HERE/"diagnosis.py"),
                lead=digest(HERE/"Receipt.json"), reviewer=digest(HERE/"verify/After.json"),
                reviewer_attribution=digest(HERE/"verify/Attribution.json"),
                trace=write("Gap_check.csv",encode_table(trace)))
if __name__=="__main__":
    summary = examine()
    write("Gap_check.json",json_bytes(summary))
    print(json.dumps(summary,indent=2))
