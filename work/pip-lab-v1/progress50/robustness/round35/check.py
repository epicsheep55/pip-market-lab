"""Reconcile the grouped, exposure and independent liquidation checks."""
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import csv
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import marks
from marks import CASES, HOURS, PINS, ROOT, guard, pinned, require

FREEZE = "210c9e93c4bde1652a249668a7f20feebf9b2d78959169bc845c8ca66e5d29b1"
COVERAGE = "8f12b87df32ce462ed940ade56c5c75a3dab2288fce4aa87c9585074d28927f4"
OWNERS = ("peer_drop", "concentration", "drawdown", "median_day", "extension",
          "horizons", "breadth", "omit_jump", "critic")
GROUPS = ("all", "zec", "other")


def duration(row, horizon):
    sold = datetime.fromisoformat(row["marks"][horizon]["exit"])
    start = datetime.fromisoformat(row["entry"])
    return int((sold-start).total_seconds()//3600)


def reconcile(k, rows, control, checks):
    name = "|".join(k)
    totals, costs, peaks, changes, times, impact = (checks[owner][name] for owner in
        ("peer_drop", "concentration", "drawdown", "median_day", "extension", "omit_jump"))
    result = []
    for cohort in GROUPS:
        group = [r for r in rows if cohort == "all" or (r["symbol"] == "ZEC") == (cohort == "zec")]
        high = peaks[cohort]
        require(len(group) == high["n"] and D(high["final_net"]) == D(totals["24"][cohort]["net"]),
                "unmatched terminal cohort")
        for h in HOURS:
            label = str(h)
            base, bridge, sensitivity = (q[label][cohort] for q in (totals, costs, impact))
            current = [r["marks"][h] for r in group]
            value = sum((D(v["credit"]) - D(r["debit"]) for r, v in zip(group, current)), D(0))
            gross = sum((D(v["gross"]) for v in current), D(0))
            require(base["n"] == bridge["count"] == sensitivity["count"] == len(group)
                    and D(base["net"]) == D(sensitivity["net"]) == D(bridge["net"]) == value
                    and D(base["gross"]) == D(bridge["gross"]) == gross
                    and gross - D(bridge["cost"]) == value
                    and base["wins"] == bridge["net_positive"], "matched lot or cost mismatch")
            elapsed = sum(duration(r, h) for r in group)
            stop_count = sum(x["reason"] == "stop" for x in current)
            gaps = sum(int(x["gap"]) for x in current)
            if cohort == "all":
                clock = times[label]
                require(elapsed == clock["hours"] and stop_count == clock["stops"]
                        and gaps == clock["gaps"] and len(group) == clock["count"]
                        and not clock["missing"] and not clock["unresolved"], "incomplete exposure")
            for period, groups in changes.items():
                left, right = period.split("-")
                entry = groups[cohort]
                if label == left or label == right:
                    column = "start_net" if label == left else "end_net"
                    require(entry["count"] == len(group) and D(entry[column]) == value
                            and D(entry["gross_delta"]) - D(entry["cost_delta"]) == D(entry["delta"]),
                            "change attribution disagreement")
            result.append(dict(window=k[0], feed=k[1], micro=k[2], group=cohort, hour=h,
                               n=len(group), net=str(value), gross=str(gross), cost=bridge["cost"],
                               mean_usd=base["mean"], mean_pct=base["mean_pct"],
                               median_pct=base["median_pct"], wins=base["wins"], erased=bridge["erased"],
                               hours=elapsed, stops=stop_count, gaps=gaps,
                               no_best=sensitivity["no_best"], no_worst=sensitivity["no_worst"]))
    require(D(totals["24"]["all"]["net"]) == D(control["cash"]) - 8
            and D(totals["24"]["other"]["net"]) == D(control["no_zec"]) - 8,
            "original account mismatch")
    return result


def archive():
    locked = json.loads(pinned(HERE/"Freeze.json", FREEZE))
    require(marks.freeze() == locked, "changed design")
    proof = json.loads(pinned(ROOT/"ideas/round35/critic/Coverage.json", COVERAGE))
    require(proof["hours"] == PINS["hours"] and proof["breadth"] == PINS["receipt"]
            and proof["checks"]["hours"] == locked["hours"], "changed archived slice")
    cases, lots, controls, origins = marks.mark_all()
    results = {name: run_path(str(HERE/name/"module.py"))["analyze"](cases) for name in OWNERS}
    repeated, critic = results["horizons"], results["critic"]
    require(repeated["rows"] == sum(locked["rows"].values()) and repeated["unique_lots"] == locked["lots"]
            and critic["unique"] == len(lots) == len(HOURS)*locked["lots"]
            and critic["checked"] == repeated["rows"]*len(HOURS)
            and critic["checked"]-critic["unique"] == repeated["matched_marks"] and not repeated["fresh"],
            "reused appointments disagree")
    summary = []
    for k in CASES:
        summary.extend(reconcile(k, cases[k], controls[k], results))
    for tag, common in results["breadth"].items():
        w, fee = tag.split("|")
        ids = [{(r["decision"], r["entry"], r["symbol"]) for r in cases[w, f, fee]}
               for f in ("kucoin", "binance")]
        shared = ids[0] & ids[1]
        require(len(shared) == common["n"], "intersection")
        for f in ("kucoin", "binance"):
            same = [r for r in cases[w, f, fee] if (r["decision"], r["entry"], r["symbol"]) in shared]
            for h in HOURS:
                for label in GROUPS:
                    rows = [r for r in same if label == "all" or (r["symbol"]=="ZEC") == (label=="zec")]
                    stats = common["marks"][str(h)][label]
                    require(len(rows) == stats["n"] and D(stats[f+"_net"]) ==
                            sum((D(r["marks"][h]["net"]) for r in rows), D(0)), "common-lot mismatch")
    proof = dict(freeze=FREEZE, shared_pricing_check=COVERAGE, origins=origins,
                 checks=results, new_observations=0, new_policy=False, live_eligible=False)
    return lots, summary, proof


def table(rows):
    out = StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def publish(lots, summary, details, record=False):
    files = {"Marks.csv": table(lots), "Cohorts.csv": table(summary),
             "Checks.json": json.dumps(details, sort_keys=True, indent=2, allow_nan=False)+"\n"}
    if record:
        require(not any((HERE/name).exists() for name in files), "preserve prior outputs")
    for name, text in files.items():
        data = text.encode()
        if record:
            with (HERE/name).open("xb") as f:
                f.write(data)
        require((HERE/name).read_bytes() == data, "result mismatch: " + name)
        print(name, len(data), sha256(data).hexdigest())


if __name__ == "__main__":
    guard()
    require(sys.argv[1:] in (["verify"], ["record"]), "expected verify or record")
    try:
        publish(*archive(), record=sys.argv[1] == "record")
    except marks.Withheld as error:
        print("WITHHELD", error.detail)
        raise
