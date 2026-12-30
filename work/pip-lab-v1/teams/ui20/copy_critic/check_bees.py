"""Verify observed chart text and first eligible exit marks from the author's CSV."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from hashlib import sha256
from csv import DictReader
import io
import json
import sys

root = Path(__file__).resolve().parent
teams = root.parents[1]
tag = sys.argv[1] if len(sys.argv)>1 else "226b69d65b15"
assert len(tag) == 12 and all(c in "0123456789abcdef" for c in tag)
capture = json.loads((root / f"BeeViews-{tag}.json").read_bytes())
assert sha256((teams.parent / f"results_room/View-{tag}.html").read_bytes()).hexdigest() == capture["sha256"]
receipt = {"preview_sha256":capture["sha256"],"source_sha256":{},"series":{}}


def read(rel):
    data = (teams / rel).read_bytes()
    receipt["source_sha256"][rel] = sha256(data).hexdigest()
    return list(DictReader(io.StringIO(data.decode("utf-8-sig"))))


def money(x, signed=False):
    sign = "−" if x < 0 else "+" if signed and x > 0 else ""
    return f"{sign}${abs(x):,.2f}"


def stamp(t):
    return f"{t.day} " + t.strftime("%b %Y, %H:%M UTC").replace("Sep ","Sept ")


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


data = read("beebots/beebots-30-days-hourly.csv")
peaks = {r["series"]:r for r in read("bee_peaks/Peaks.csv")}
snapshots = {r["series"]:r for r in read("bee_peaks/Snapshots.csv")}
decisions = {(r["account"],r["rule"]):r for r in read("execution20/bee_exit/Decisions.csv")
             if r["evidence"]=="continuous"}
times = [datetime.fromisoformat(r["hour_utc"]) for r in data]
titles = {"total":"All three", "breezy":"Breezy","bizzy":"Bizzy","boozy":"Boozy"}
series = {k:[D(r[k+"_usd"]) for r in data] for k in titles}
bases = {k:D(999 if k=="total" else 333) for k in titles}
at = {k:v.index(max(v)) for k,v in series.items()}
assert len(data) == len(set(times)) == 632 and times == sorted(times)
assert len(decisions) == 16
assert sum(v > 1000 for v in series["total"]) == 13
above_together = sum(all(series[k][i]>333 for k in titles if k!="total") for i in range(len(times)))
assert above_together == 0
receipt["all_three_above_at_once"] = above_together
receipt["combined_above_1000"] = sum(v>1000 for v in series["total"])
receipt["combined_above_999"] = sum(v>999 for v in series["total"])
one_hour = timedelta(hours=1)


def first_event(values, base, rule):
    threshold = int(rule[-1])
    high = values[0]
    for i, (t,value) in enumerate(zip(times,values,strict=True)):
        if i and t-times[i-1] != one_hour:
            return ("history_gap",times[i-1]+one_hour)
        high = max(high,value)
        reached = (100*high >= 101*base and 100*value <= 99*high if rule=="trail_1"
                   else 100*value >= (100+threshold)*base)
        if reached:
            assert times[i+1] == t+one_hour
            return ("next_mark",t,value,times[i+1],values[i+1])
    raise ValueError("No event within the observed interval")


known, gaps = 0, []
one_percent = {}
for k,values in series.items():
    table = capture["series"][k]
    i=at[k]
    assert int(table["chartHigh"]) == int(times[i].timestamp())
    assert stamp(times[i]) in table["headline"]["topHour"]
    assert money(max(values)-values[-1]) in table["headline"]["readout"]
    assert snapshots[k]["hour_utc"]==iso(times[i])
    assert peaks[k]["peak_utc"]==iso(times[i])
    record = {"peak_utc":iso(times[i]),"same_hour_usd":{},"decisions":{}}
    receipt["series"][k] = record
    for who,other in series.items():
        base = bases[who]
        high = max(other)
        count = sum(v>base for v in other)
        assert other[i]*100 == int(snapshots[k][who])
        assert high*100 == int(peaks[who]["peak"]) and count == int(peaks[who]["above"])
        shown = table["rows"][who]
        assert shown[0] == [titles[who],f"${base} start"]
        assert shown[1] == [money(other[i]),money(other[i]-base,True)]
        assert shown[2][0] == money(high) and shown[2][1].endswith(f"+{(high/base-1)*100:.2f}%")
        assert shown[3] == [money(other[-1]),money(other[-1]-base,True)]
        assert shown[4] == [f"{count} / 632","above start"]
        record["same_hour_usd"][who] = str(other[i])
    for rule in ("fixed_1","fixed_2","fixed_5","trail_1"):
        shown = table["comparisons"][rule]
        raw = decisions[k,rule]
        event = first_event(values,bases[k],rule)
        assert event[0] == raw["status"]
        if event[0] == "history_gap":
            gaps.append([k,rule])
            assert iso(event[1])==raw["stopped_at_first_gap_utc"]
            assert shown["result"][0] == ["First missing hour","Data gap",stamp(event[1])]
            assert [r[1] for r in shown["result"][1:]] == ["Unknown","Unknown"]
            record["decisions"][rule] = {"unknown_from":iso(event[1])}
            continue
        _,t,x,u,y = event
        known += 1
        diff = y-bases[k]
        assert (iso(t),x,iso(u),y,diff)==(raw["trigger_utc"],D(raw["trigger_usd"]),
            raw["needed_next_utc"],D(raw["reading_or_continued_usd"]),D(raw["change_before_ai"]))
        assert shown["result"][0] == ["Signal",money(x),stamp(t)]
        assert shown["result"][1] == ["One hour later",money(y),stamp(u)]
        assert shown["result"][2] == ["From the start",money(diff,True),"Before the AI bill"]
        if k == "total":
            assert money(y-D("42.35")) in shown["verdict"]
            assert money(diff-D("42.35"),True) in shown["verdict"]
        else:
            assert "unknown" in shown["verdict"]
        if rule=="fixed_1": one_percent[k] = y
        record["decisions"][rule] = {"trigger":iso(t),"next":iso(u),"next_usd":str(y)}

assert known == 12 and len(gaps) == 4
independent = sum(v for k,v in one_percent.items() if k!="total")
combined = one_percent["total"]
assert independent==D("1027.41") and combined==D("996.78")
separate_text = capture["series"]["total"]["headline"]["exitFinding"]
assert all(money(x) in separate_text for x in [independent,combined,independent-D("42.35")])
receipt.update({"known":known,"gap_cases":gaps,"separate_1pct":str(independent),"combined_1pct":str(combined)})
out = root / f"BeeCheck-{tag}.json"
if not out.exists():
    with out.open("x",encoding="utf-8") as f:
        json.dump(receipt,f,indent=2)
        f.write("\n")
assert receipt == json.loads(out.read_bytes())
print("All 16 same-hour comparisons, 12 known next marks and four gap cases match.")
