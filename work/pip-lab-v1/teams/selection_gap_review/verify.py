"""PIP-131. Fixed-ticket paper comparisons using only pinned local archives."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import floor, isfinite
from pathlib import Path
from struct import Struct

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PIN = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
RECEIPT = "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"
BAR = Struct("<7d")
SOL = {"majors": "SOLUSDT", "solana": "SOLUSDC"}
FIXED, MULT = 6200, (9980 / 10000)**2
HOUR = 3600


def require(ok, label):
    if not ok:
        raise ValueError(label)


def load(path, stamp):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == stamp, "source digest changed")
    return raw


def when(month):
    return int(datetime.strptime(month, "%Y-%m").replace(tzinfo=timezone.utc).timestamp())


class Archive:
    def __init__(self, basket, pins):
        raw = load(LAB / "inputs" / (basket+".json"), pins["json"])
        bars = load(LAB / "inputs" / (basket+".bin"), pins["bin"])
        meta = json.loads(raw)
        self.epoch = meta["start"]
        self.hours = meta["hours"]
        n = self.hours
        self.coin = SOL[basket]
        require(meta["group"] == basket and meta["sha"] == pins["bin"] and
                meta["bar"] == "open high low close quote count takerQuote" and
                len(set(meta["symbols"])) == len(meta["symbols"]) == 7 and self.coin in meta["symbols"]
                and len(bars) == 7*n*BAR.size and self.epoch+n*HOUR == meta["end"], "hourly archive")
        self.quotes = {}
        for index, name in enumerate(meta["symbols"]):
            block = memoryview(bars)[index*n*BAR.size:(index+1)*n*BAR.size]
            self.quotes[name] = [(row[0], row[2]) for row in BAR.iter_unpack(block)]

    def window(self, symbol, entry, hours):
        index, remainder = divmod(entry-self.epoch, HOUR)
        require(remainder == 0 and 0 <= index <= index+hours < self.hours and symbol in self.quotes,
                "entry or horizon outside archive")
        return self.quotes[symbol][index:index+hours+1]


def valid(x):
    return isfinite(x) and x > 0


def exit_projection(bars, *, use_stop=True, full_coverage=True):
    """Return (elapsed hours, reason, raw ratio). Last bar is the scheduled open."""
    if not bars or not valid(bars[0][0]):
        return None
    if full_coverage and not all(valid(o) for o, _ in bars):
        return None
    if full_coverage and use_stop and not all(valid(low) and low <= o for o, low in bars[:-1]):
        return None
    origin = bars[0][0]
    if use_stop:
        for i, (o, low) in enumerate(bars[:-1]):
            if not valid(o) or not valid(low) or low > o:
                return None
            if low <= origin * 0.85:
                return i, "stop", min(0.85, o/origin)
    return (len(bars)-1, "time", bars[-1][0]/origin) if valid(bars[-1][0]) else None


def money(size, ratio):
    # Follow the published gross convention, including the difference between its
    # rounded price ratio and the unrounded ratio used for the booked net.
    gross = floor(size * round(ratio, 12)) - size
    net = floor(size * MULT * ratio) - size - FIXED
    return gross, net


def blank():
    return dict(trades=0, stops=0, stopped_net=0, gross=0, fixed=0, variable_and_floor=0, charges=0, net=0)


def include(result, size, projection):
    _, reason, ratio = projection
    gross, net = money(size, ratio)
    result["trades"] += 1
    result["gross"] += gross
    result["net"] += net
    result["fixed"] += FIXED
    result["charges"] += gross-net
    result["variable_and_floor"] += gross-net-FIXED
    if reason == "stop":
        result["stops"] += 1
        result["stopped_net"] += net
    return net


def build(case, hours, archive):
    actual, sol, timed, alternative = (blank() for _ in range(4))
    complete, timed_complete = True, True
    enter_min, exit_max = when(case["start"]), when(case["end"])
    balance, available, last_sol_exit = 8000000, enter_min, enter_min
    coverage = Counter(dict(entries=0, scheduled_exits=0, stopped_exits=0, own_planned_endpoints=0,
                            sol_selected=0, full_intervals=0, overlapping_entries=0, same_hour_turnover=0,
                            actual_gap_stops=0, sol_gap_stops=0, sol_entered_same_hour_stop=0,
                            both_stopped=0, only_actual_stopped=0, only_sol_stopped=0, both_timed=0))
    for decision, symbol, enter, leave, reason, size, rounded, booked, after in case["trades"]:
        require(available <= decision and enter == decision+HOUR and enter+hours*HOUR < exit_max,
                "source sequence")
        require(size == min(620000, (min(820000, balance//10)-FIXED)//10000*10000) >= 420000,
                "source sizing")
        original = exit_projection(archive.window(symbol, enter, hours), full_coverage=False)
        require(original is not None and (enter+original[0]*HOUR, original[1], round(original[2],12)) ==
                (leave, reason, rounded), "source price or exit")
        balance += include(actual, size, original)
        require(balance == after and money(size, original[2])[1] == booked, "source settlement")
        available = leave + 1
        bars = archive.window(archive.coin, enter, hours)
        coverage["entries"] += valid(bars[0][0])
        coverage["own_planned_endpoints"] += valid(bars[-1][0])
        coverage["stopped_exits" if reason == "stop" else "scheduled_exits"] += valid(bars[original[0]][0])
        coverage["sol_selected"] += symbol == archive.coin
        coverage["actual_gap_stops"] += reason == "stop" and original[2] < 0.85
        comparator = exit_projection(bars)
        if comparator is None:
            complete = False
        else:
            coverage["full_intervals"] += 1
            coverage["overlapping_entries"] += enter < last_sol_exit
            coverage["same_hour_turnover"] += enter == last_sol_exit
            coverage["sol_gap_stops"] += comparator[1] == "stop" and comparator[2] < 0.85
            coverage["sol_entered_same_hour_stop"] += comparator[0] == 0
            direction = {("time", "time"): "both_timed", ("stop", "stop"): "both_stopped",
                         ("time", "stop"): "only_sol_stopped", ("stop", "time"): "only_actual_stopped"}
            coverage[direction[reason, comparator[1]]] += 1
            last_sol_exit = max(last_sol_exit, enter+comparator[0]*HOUR)
            include(sol, size, comparator)
            if symbol == archive.coin:
                require(comparator == original, "SOL self-comparison")
        if reason == "time":
            include(timed, size, original)
            benchmark = exit_projection(bars, use_stop=False)
            if benchmark is None:
                timed_complete = False
            else:
                require(enter+benchmark[0]*HOUR == leave, "scheduled alignment")
                include(alternative, size, benchmark)
    require(actual["trades"] == case["n"] and case["net"] == case["closed_net"] == actual["net"]
            and actual["charges"] == case["cost_total"] and timed["net"]+actual["stopped_net"] == actual["net"]
            and actual["stops"] == case["audit"].get("stop",0) and timed["trades"] == case["audit"].get("time",0),
            "booked result or classification")
    return dict(actual=actual, sol=sol if complete else None, actual_timed=timed,
                sol_timed=alternative if timed_complete else None,
                actual_minus_sol=actual["net"]-sol["net"] if complete else None,
                timed_minus_sol=timed["net"]-alternative["net"] if timed_complete else None, coverage=dict(coverage))


def describe(paths):
    summary = Counter({k+"_missing": 0 for k in ("actual", "sol", "actual_timed", "sol_timed")})
    coverage = Counter()
    for case in paths:
        coverage.update(case["coverage"])
        summary["completed"] += 1
        summary["overlap_paths"] += bool(case["coverage"]["overlapping_entries"])
        summary["all_sol_paths"] += case["coverage"]["sol_selected"] == case["actual"]["trades"]
        summary["actual_gross_gain_below_fixed"] += 0 < case["actual"]["gross"] < case["actual"]["fixed"]
        summary["negative_gross_but_timed_positive"] += case["actual"]["gross"] < 0 < case["actual_timed"]["gross"]
        for label in ("actual", "sol", "actual_timed", "sol_timed"):
            x = case[label]
            if x is None:
                summary[label+"_missing"] += 1
                continue
            require(x["gross"]-x["charges"] == x["net"] and
                    x["fixed"]+x["variable_and_floor"] == x["charges"], "charge bridge")
            summary[label+"_stops"] += x["stops"]
            summary[label+"_paths_with_stops"] += x["stops"] > 0
            summary[label+"_positive_gross"] += x["gross"] > 0
            summary[label+"_positive_net"] += x["net"] > 0
            summary[label+"_negative_net"] += x["net"] < 0
        for left,right,tag in (("actual","sol","all"), ("actual_timed","sol_timed","timed")):
            if case[right] is None:
                continue
            require(case[left]["trades"] == case[right]["trades"] and
                    case[left]["fixed"] == case[right]["fixed"], "paired-ticket count")
            for field in ("gross","net"):
                diff = case[left][field] - case[right][field]
                for kind, flag in (("ahead",diff > 0),("equal",diff == 0),("behind",diff < 0)):
                    summary[f"{tag}_{field}_{kind}"] += flag
            summary[tag+"_positive_against_negative"] += case[left]["net"] > 0 > case[right]["net"]
            summary[tag+"_ahead_but_lost"] += case[right]["net"] < case[left]["net"] < 0
    return dict(counts=dict(summary), coverage=dict(coverage))


def calculate():
    plan = json.loads(load(LAB / "protocol.json", PIN))["data"]
    release = json.loads(load(LAB / "run01/receipt.json", RECEIPT))
    require(release["plan"] == PIN and ["standard", 20, 3100] in plan["scenarios"]
            and plan["start"] == 8000000, "cost assumption")
    load(LAB/"Study.md", plan["spec"])
    arm_pins = {r["worker"]: r["sha"] for r in release["records"]}
    require(len(release["records"]) == 12 and set(arm_pins) == set(range(1,13)), "arm manifest")
    archives = {name: Archive(name, plan["sources"][name]) for name in SOL}
    results, unresolved = {g:{} for g in SOL}, []
    for i, stamp in arm_pins.items():
        doc = json.loads(load(LAB/f"run01/arm-{i:02d}.json",stamp))
        require(doc["arm"] == i and doc["plan"] == PIN and set(doc["books"]) == set(SOL), "arm linkage")
        for group, book in doc["books"].items():
            hours = plan["hours"][i-1]
            require(book["id"] == i and book["duration"] == hours and book["label"] == plan["arms"][i-1],
                    "rule mismatch")
            cases = [c for c in book["outcomes"] if c["phase"] == "later" and c["scenario"] == "standard"]
            require(len(cases) == 1, "case coverage")
            q = cases[0]
            require(q["id"] == i and q["group"] == group and (q["bps"], q["fee"]) == (20,3100)
                    and [q["start"],q["end"]] == plan["periods"][group][-2:]
                    and (q["net"] is None) == (q["unresolved"] is not None), "scope")
            if q["net"] is None:
                unresolved.append(f"{group}-{i:02d}")
            else:
                results[group][f"{i:02d}"] = dict(rule=book["label"], hours=hours, **build(q, hours, archives[group]))
    done = [s for group in results.values() for s in group.values()]
    require(len(done)==19 and len(unresolved)==5, "later coverage")
    return dict(units="signed integer microdollars, except counts", protocol=PIN, receipt=RECEIPT,
                review_plan_sha256=sha256((HERE / "Plan.md").read_bytes()).hexdigest(),
                input_pins={k:{ext:plan["sources"][k][ext] for ext in ("json","bin")} for k in SOL},
                arm_pins=arm_pins, code_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                excluded_unresolved=unresolved, summary=describe(done), by_basket={k:describe(v.values()) for k,v in results.items()},
                paths=results)


if __name__ == "__main__":
    print(json.dumps(calculate(), sort_keys=True, indent=2))
