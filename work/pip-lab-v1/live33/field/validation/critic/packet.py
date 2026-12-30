"""Read only 12 sanitized screens and four saved local dashboard replies."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[2] / "operator"
SERVED = (17742, 17743, 17744, 17747)


def require(value, note):
    if not value:
        raise ValueError(note)


def read(folder, cycle, pins):
    key = f"{folder}/{cycle}.json"
    raw = (PUBLIC / key).read_bytes()
    pins[key] = sha256(raw).hexdigest()
    row = json.loads(raw, parse_float=Decimal)
    require(row["cycle"] == cycle and type(row["cycle"]) is int, key)
    return row


def joins(s, d):
    return (s["cycle"] == d["cycle"] == d["monitor"]["cycle"]
            and s["at"] == d["at"] == d["monitor"]["at"])


def compute():
    labels, states, gates = Counter(), Counter(), Counter()
    pins, screens, replies = {}, {}, {}
    previous = 0
    ballots = candidates = reports = 0
    for cycle in range(17738, 17750):
        s = screens[cycle] = read("screens", cycle, pins)
        c, rows, kinds = s["counts"], s["row_counts"], Counter(s["label_totals"])
        n = c["candidates"]
        require(previous < s["at"] <= Decimal(c["now_ms"]) / 1000, cycle)
        previous = s["at"]
        require(all(type(x) is int and x >= 0 for x in [n, *kinds.values(),
                c["complete"], c["requested"], s["failed"], s["skipped"], c["fresh_until_ms"]]), cycle)
        require(sum(kinds.values()) == n == rows["matched"] == rows["reference"]
                and rows.get("unmatched", 0) == 0 and rows["ballots"] == 12*n, cycle)
        require(kinds["safety"] + kinds["recency"] == s["skipped"] and
                kinds["entry_split_refused"] == c["requested"] == s["failed"] == n-s["skipped"], cycle)
        require(c["reports"]+c["omissions"] == n and c["omissions"] == int(cycle == 17743), cycle)
        require(c["workers"] == 12 and c["holds"] == 0 and c["risk_outage"] is False, cycle)
        require(s["price_marks"] is True and s["projected"] is True and s["quote_health"] is False
                and s["technical_pass"] is False and c["complete"] == c["fresh_until_ms"] == 0, cycle)
        require(all(rows.get(key, 0) == 0 for key in
                ("approved","entered","risk_yes","fresh_rows","pair_50","pair_82")), cycle)
        state = "failed" if s["failed"] else "safety_skipped" if kinds["safety"] == n else "skipped"
        gate = "partial_reports" if c["omissions"] else "no_pair" if s["failed"] else "no_checks"
        require(state == s["state"] and gate == s["gate"], cycle)
        labels.update(kinds)
        states[state] += 1
        gates[gate] += 1
        candidates += n
        reports += c["reports"]
        ballots += rows["ballots"]
    for cycle in SERVED:
        d = replies[cycle] = read("loopback", cycle, pins)
        s = screens[cycle]
        c, m = s["counts"], d["monitor"]
        require(joins(s, d) and s["at"] <= d["before"] <= d["after"] < screens[cycle+1]["at"], cycle)
        require(int(d["before"]) <= d["checked_at"] <= int(d["after"]), cycle)
        require(d["script_verified"] is True and d["watch_only"] is True and d["workers"] == c["workers"]
                and d["state"] == s["state"] and d["recent"] is s["quote_health"], cycle)
        require(d["candidates"] == c["candidates"] and m["failed"] == s["failed"]
                and m["skipped"] == s["skipped"] and m["requested"] == c["requested"]
                and m["complete"] == c["complete"] and m["fresh_until"] * 1000 == c["fresh_until_ms"], cycle)
    def weak_key(d):
        return (d["candidates"], d["workers"], d["state"], d["recent"],
                *(d["monitor"][k] for k in ("requested","failed","complete","skipped","fresh_until")))
    twins = [i for i in SERVED if weak_key(replies[i]) == weak_key(replies[17742])]
    require(twins == [17742,17744,17747], "weak keys")
    mismatches = sum(not joins(screens[i], replies[j]) for i in twins for j in twins if i != j)
    require(mismatches == 6, "incorrect crossing")
    return dict(screens=len(screens), served=list(SERVED), candidates=candidates, reports=reports,
                ballots=ballots, labels=dict(labels), states=dict(states), gates=dict(gates),
                projected=12, price_marks=12, quote_health_true=0, complete=0,
                rejected_crossings=mismatches, same_count_cycles=twins, source_hashes=pins)


def verify():
    result = compute()
    require(result == json.loads((HERE / "Packet.json").read_bytes()), "packet changed")
    return len(result["source_hashes"])


if __name__ == "__main__":
    print(verify())
