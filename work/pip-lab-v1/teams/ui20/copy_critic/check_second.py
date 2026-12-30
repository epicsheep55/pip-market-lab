"""Check the second caption capture and derive above-allocation observations offline."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
import re

here = Path(__file__).resolve().parent
lab = here.parents[2]
tag = "b93e9646fb2d"
raw = (lab / f"results_room/View-{tag}.html").read_bytes()
doc = json.loads((here / f"Observed-{tag}.json").read_bytes())
assert sha256(raw).hexdigest() == doc["sha256"]
assert b"No connected wallet or live orders." in raw and b"connect-src 'none'" in raw
assert b"form-action 'none'" in raw and doc["blocked"] == 0
assert not re.search(rb"<form\b|<script\b[^>]*\bsrc=|\bfetch\s*\(|\bnew WebSocket\b", raw, re.I)
assert len({(s["study"], s["fee"], s["view"]) for s in doc["states"]}) == 24
assert "separate test at standard costs" in doc["studies"]["jev"]["lessons"]
assert "recording freeze" in doc["studies"]["bees"]["lessons"]
for s in doc["states"]:
    if s["study"] == "vibe":
        check = next(path for title, path in s["sources"] if title.startswith("Independent"))
        assert check == ("teams/replication20/replication_critic/README.md" if s["view"] == "whole"
                         else "teams/vibe_cross/critic/Review.md")
        assert "Strategy drawdown from daily closes" in s["readout"]
    if s["study"] == "jev" and s["fee"] == "stress":
        assert ("same 91 sales" if s["view"] == "late" else "same 93 sales") in s["detail"]
        assert "None covered costs" in s["readout"]
    if s["study"] == "bees" and s["view"] == "total":
        assert "settlements are unverified" in s["detail"] and "once" in s["detail"]

data = (lab / "teams/beebots/beebots-30-days-hourly.csv").read_bytes()
rows = list(csv.DictReader(io.StringIO(data.decode("utf8"))))
times = [datetime.fromisoformat(row["hour_utc"]) for row in rows]
assert len(times) == 632 and times == sorted(set(times))
assert [b-a for a,b in zip(times,times[1:]) if b-a != timedelta(hours=1)] == [
    timedelta(hours=15), timedelta(hours=76)]
series = {}
for name in ["breezy", "bizzy", "boozy", "total"]:
    initial = Decimal(999 if name == "total" else 333)
    values = [Decimal(row[name+"_usd"]) for row in rows]
    high = max(values)
    groups = []
    for i, value in enumerate(values):
        if value <= initial:
            continue
        if not groups or times[i]-times[groups[-1][-1]] != timedelta(hours=1):
            groups.append([])
        groups[-1].append(i)
    longest = max(groups, key=len)
    series[name] = {
        "allocation_dollars": int(initial), "observations": len(values),
        "above": sum(map(len, groups)), "equal": values.count(initial),
        "below": sum(v < initial for v in values),
        "observed_high": f"{high:.2f}", "high_at": rows[values.index(high)]["hour_utc"],
        "percent_over_allocation_at_high": f"{100 * (high-initial)/initial:.2f}",
        "last_mark": f"{values[-1]:.2f}", "separate_groups": len(groups),
        "longest_group_readings": len(longest),
        "first_and_last_utc": [rows[i]["hour_utc"] for i in [longest[0],longest[-1]]]
    }
assert [v["above"] for v in series.values()] == [213,7,18,16]
receipt = {"preview_sha256": doc["sha256"], "priority_corrections": 4,
           "states": 24, "hourly_csv_sha256": sha256(data).hexdigest(), "series": series}
out = here / f"Second-{tag}.json"
if not out.exists():
    with out.open("x",encoding="utf8") as f:
        json.dump(receipt,f,indent=2)
        f.write("\n")
assert receipt == json.loads(out.read_bytes())
print("24 selected states, four priority items and four public series checked.")
