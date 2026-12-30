"""Independent serial reconstruction on the frozen US adjusted proxy. No price exports."""
import csv
from datetime import date
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
COMPANIES = "COST GOOGL JNJ JPM KO NVDA WMT XOM".split()


def inspect_archive():
    raw = ROOT.parents[1] / "multi_asset/Adjusted.csv"
    assert sha256(raw.read_bytes()).hexdigest() == "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
    n = {"early":0, "late":0}
    gaps = {"early":[],"late":[]}
    previous = prices = leader = active = None
    with raw.open(encoding="utf8",newline="") as f:
        for row in csv.DictReader(f):
            day = date.fromisoformat(row["Date"])
            if day < date(2016,1,1) or day > date(2026,6,30):
                continue
            part = "early" if day.year < 2021 else "late"
            if active != part:
                active = part
                previous = prices = leader = None
            n[part] += 1
            current = {c:D(row[c]) for c in COMPANIES}
            assert all(v.is_finite() and v>0 for v in current.values())
            if previous is not None:
                assert 1 <= (day-previous).days <= 7
                moves = {c:100*(current[c]-prices[c])/prices[c] for c in COMPANIES}
                center = median(moves.values())
                deviation = {c:abs(v-center) for c,v in moves.items()}
                # Score the previous day's already-fixed name before assigning today's leader.
                if leader is not None:
                    gap = deviation[leader] - sum(v for c,v in deviation.items() if c!=leader)/7
                    assert abs(gap) > D("1e-40")
                    gaps[part].append(gap)
                order = sorted(deviation,key=deviation.get,reverse=True)
                assert deviation[order[0]]-deviation[order[1]] > D("1e-40")
                leader = order[0]
            previous, prices = day, current
    n["pooled"] = sum(n.values())
    gaps["pooled"] = gaps["early"]+gaps["late"]
    return n,gaps


def check(aggregates):
    with localcontext() as ctx:
        ctx.prec=72
        n,gaps = inspect_archive()
        for key,series in gaps.items():
            a = aggregates[key]
            assert n[key]==a["sessions"]
            assert len(series)==a["eligible"]==a["triples"]
            assert not any(a[k] for k in ("multi_leader","all_tied","missing","date_gap","ties"))
            assert sum(x>0 for x in series)==a["wins"]
            assert sum(x<0 for x in series)==a["losses"]
            rate = D(100*a["wins"])/len(series)
            mean = sum(series)/len(series)
            assert format(rate,".12f")==a["win_pct"]
            assert format(mean,".12f")==a["mean_gap_pp"]
            assert a["passed"]==(rate>50 and mean>0)
        assert aggregates["passed"] == all(aggregates[key]["passed"] for key in ("early","late"))
        return len(gaps["pooled"])
