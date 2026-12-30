"""Check reported totals by recounting the independent portable projection."""
from collections import Counter, defaultdict
import csv
import gzip
import json

import audit as a
import portable


def add_timing(out, flags, tick, hold, end):
    out["count"] += 1
    first, last = tick+1, tick+1+hold
    if last >= end:
        out["boundary"] += 1
        return
    out["eligible"] += 1
    left, right = flags[first], flags[last]
    prefix = ("none", "on_time", "late")
    out["open_"+prefix[left]] += 1
    out["exit_"+prefix[right]] += 1
    if left != 1:
        out["no_entry" if left == 0 else "late_entry"] += 1
    elif right != 1:
        out["no_exit" if right == 0 else "late_exit"] += 1
    else:
        out["all_ontime"] += 1
    if left and right:
        out["both_present"] += 1
        if all(flags[first:last+1]):
            out["both_and_continuous"] += 1
            if left == right == 1:
                out["timely_and_continuous"] += 1


def compare():
    portable.run()
    parent = json.loads((a.D.parent/"report.json").read_bytes())
    a.require(parent["files"]["choices.csv.gz"] == a.sha(a.PAIRS), "choice file digest")
    masks = gzip.decompress(portable.FILE.read_bytes())[len(a.TICKS)*12:]
    bits = {s:masks[i*a.N:(i+1)*a.N] for i, s in enumerate(a.ASSETS)}
    coverage = defaultdict(Counter)
    for tick in a.TICKS:
        eligible = [s for s, mask in bits.items() if all(mask[tick-168:tick])]
        phase = next(p for p,end in zip(a.PHASES,a.ENDS) if tick < end)
        for group in ("all",phase):
            v = coverage[group]
            v["ticks"] += 1
            v["usdc_histories"] += len(eligible)
            v["usdc_seven"] += len(eligible) == 7
            v["usdc_ready"] += len(eligible) >= 4
            v.update("usdc_"+s for s in eligible)
    for group, v in coverage.items():
        for key, value in v.items():
            a.require(parent["coverage"][group][key] == value, "coverage "+group+" "+key)
    timing = defaultdict(lambda: defaultdict(Counter))
    decisions = defaultdict(Counter)
    names = {"usdt_only":"added","changed":"replaced","same":"same",
             "usdc_only":"lost","neither":"both_blank"}
    with gzip.open(a.PAIRS, "rt", encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            tick = (int(row["t"])-a.BASE)//3600
            hold = a.HOURS[int(row["arm"])-1]
            native, other = row["usdc"], row["usdt"]
            key = names[a.category(native, other)]
            end = next(end for end in a.ENDS if tick < end)
            for group in ("all",row["phase"]):
                dec = decisions[group]
                dec["ticks"] += 1
                dec[key] += 1
                if native:
                    dec["usdc"] += 1
                    add_timing(timing[group]["usdc"], bits[native], tick, hold, end)
                if other:
                    dec["usdt"] += 1
                    fields = ["usdt",key]
                    if not all(bits[other][tick-168:tick]):
                        fields.append("native_history_missing")
                    for field in fields:
                        add_timing(timing[group][field], bits[other], tick, hold, end)
    for group, dec in decisions.items():
        reported = parent["aggregate"][group]
        for key,value in dec.items():
            a.require(reported["decisions"][key] == value, "decision "+group+" "+key)
        for field, counts in timing[group].items():
            existing = reported["timing"][field]
            a.require(Counter(existing) == counts, "timing "+group+" "+field)
    print("USDC coverage, decisions and timing match the original report for every phase and overall.")


if __name__ == "__main__":
    compare()
