"""Post-score audit of the arithmetic attribution. No new candidate or window."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from rebuild import EDGES, HERE, TEST, Market, bytestring, digest, immutable, need, replay
from challenge import archive


def calculate(group, runs):
    market = Market(group)
    begin, end = (market.index(EDGES[group][j]) for j in (0, -1))
    base, revised = (replay(market, begin, end, rule, "standard") for rule in ("fixed", "reset"))
    for rule, result in zip(("fixed", "reset"), (base, revised)):
        saved = runs[f"{group}|full|{rule}|standard|"]
        need(saved["trades_hash"] == sha256(bytestring(result["events"])).hexdigest())
        need(saved["reset_hash"] == sha256(bytestring(result["history"])).hexdigest())
    direct = {(d, s) for d, s, kind in revised["history"] if kind == "blocked"}
    revised_set = {(x[0], x[1]): x for x in revised["events"]}
    fixed_set = {(x[0], x[1]): x for x in base["events"]}
    need(len(revised_set) == len(revised["events"]) and len(fixed_set) == len(base["events"]))
    shared = fixed_set.keys() & revised_set.keys()
    need(all(fixed_set[k][:-1] == revised_set[k][:-1] for k in shared))
    fixed_only = fixed_set.keys() - shared
    blocked = fixed_only & direct
    occupied = fixed_only - blocked
    need(all(any(row[2] <= d <= row[3] for row in revised["events"]) for d, _ in occupied))
    need(not any(any(row[2] <= d <= row[3] for row in revised["events"]) for d, _ in blocked))
    def bucket(mapping, selected):
        rows = [mapping[k] for k in sorted(selected)]
        winner = max(rows, key=lambda r: r[7])
        gross = 0
        for row in rows:
            series = market.series[row[1]][0]
            i, j = [(row[q]-market.epoch)//3600 for q in (2,3)]
            ratio = series[j]/series[i]
            if row[4] == "stop":
                ratio = min(0.85, ratio)
            gross += int(row[5] * ratio) - row[5]
        net = sum(row[7] for row in rows)
        zec = sum(row[7] for row in rows if row[1] == "ZECUSDT")
        return dict(count=len(rows), net=net, raw=gross, friction=gross-net, zec_net=zec,
                    top=dict(symbol=winner[1], net=winner[7],
                             decision=datetime.fromtimestamp(winner[0], timezone.utc).isoformat()))
    def ex_zec(result):
        return sum(row[7] for row in result["events"] if row[1] != "ZECUSDT")
    return dict(same_decision=bucket(fixed_set, shared),
                only_reset=bucket(revised_set, revised_set.keys()-shared),
                fixed_when_busy=bucket(fixed_set, occupied), fixed_when_blocked=bucket(fixed_set, blocked),
                fixed_less_reset=base["terminal"] - revised["terminal"],
                fixed_less_reset_excluding_zec_rows=ex_zec(base)-ex_zec(revised))


if __name__ == "__main__":
    runs = archive()
    proof = json.loads((TEST / "trace.json").read_bytes())["sealed"]
    need(proof["source"] == digest(TEST / "receipt.json"))
    need(proof["code"] == digest(TEST / "trace.py"))
    for group in EDGES:
        need(calculate(group, runs) == proof[group], group)
    immutable("pairing.json", bytestring(dict(source=digest(TEST / "trace.json"),
                                            check=digest(HERE / "pairing.py"),
                                            base=digest(HERE / "receipt.json"),
                                            matched_buckets=8, timing="post-score")))
    print("All eight diagnostic buckets and both aggregate deltas per basket agree")
