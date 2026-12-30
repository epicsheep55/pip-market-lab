"""PIP-394. Count only retained fields from the closed synthetic trace disclosure."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

_FILE = Path(__file__).resolve().parents[2] / "round47/Traces.json"
_PIN = "290e995e2d45ce613a88ff76d2c02ffafb66fe035e5ceb180a8c6ee9556a9e8c"


def _validate(trace):
    assert set(trace) == {"calls", "complete", "end", "held", "minima", "n", "next_alternate", "status"}
    assert set(trace["status"]) == {"A", "B", "C"}
    assert trace["n"] == len(trace["calls"]) <= 7
    done = set(trace["complete"])
    assert len(done) == len(trace["complete"])
    assert done == set(trace["minima"]) == {k for k, v in trace["status"].items() if v == "verified"}
    assert all(type(n) is int and n > 0 for n in trace["minima"].values())
    previous = 0
    for index, event in enumerate(trace["calls"]):
        assert len(event) in (3, 4) and event[0] in trace["status"]
        assert event[1] in {"buy", "buy_retry", "sale", "sale_retry"}
        assert previous <= event[2] <= trace["end"]
        if len(event) == 4:
            assert event[2] <= event[3] <= trace["end"]
            previous = event[3]
        else:
            assert index == trace["n"] - 1 and trace["end"] == 20
            assert trace["status"][event[0]] == "exit quote timed out"
    for who in done:
        legs = [e[1] for e in trace["calls"] if e[0] == who and len(e) == 4]
        assert legs[0] == "buy" and legs[-1] in ("sale", "sale_retry")


def _summary(traces):
    statuses = Counter(s for r in traces for s in r["status"].values())
    calls = [call for r in traces for call in r["calls"]]
    return dict(starts=len(calls), recorded_ends=sum(len(call) == 4 for call in calls),
                starts_without_end=sum(len(call) == 3 for call in calls),
                completed_pairs=statuses["verified"], terminal_failures=sum(statuses.values()) - statuses["verified"],
                failure_counts={k: n for k, n in sorted(statuses.items()) if k != "verified"})


def check():
    if not __debug__ or _FILE.resolve(strict=True) != _FILE:
        raise ValueError("static trace checks unavailable")
    raw = _FILE.read_bytes()
    if sha256(raw).hexdigest() != _PIN:
        raise ValueError("trace disclosure changed")
    doc = json.loads(raw)
    groups = doc["cases"]
    pairs = {name: r for name, r in groups.items() if "before" in r and "strict" in r}
    assert set(groups) - set(pairs) == {"prior_pair_queue"}
    assert len(pairs) == 6
    lost, gained, rows = Counter(), Counter(), []
    for name, group in sorted(pairs.items()):
        first, second = group["before"], group["strict"]
        for trace in (first, second):
            _validate(trace)
        earlier, later = set(first["complete"]), set(second["complete"])
        assert not earlier & later and "C" in earlier
        lost.update(earlier - later)
        gained.update(later - earlier)
        delta = second["n"] - first["n"]
        rows.append(dict(name=name, before_only=sorted(earlier - later), strict_only=sorted(later - earlier),
                         before_starts=first["n"], strict_starts=second["n"], extra_starts=delta,
                         C_minimum=first["minima"]["C"], C_terminal=second["status"]["C"]))
    assert lost == {"A": 1, "C": 6} and gained == {"B": 2}
    assert pairs["warm_nonfinite"]["strict"]["status"]["A"] == "entry unavailable"
    assert Counter(r["C_terminal"] for r in rows) == {"exit quote timed out": 4, "entry unsupported SOL bridge": 2}
    assert Counter(r["extra_starts"] for r in rows) == {1: 3, 0: 1, -3: 2}
    assert [r["name"] for r in rows if r["C_minimum"] == 516152] == ["direct_floor_control"]
    assert sum(r["C_minimum"] == 486374 for r in rows) == 5
    early, late = [_summary([r[version] for r in pairs.values()]) for version in ("before", "strict")]
    assert (early["starts"], early["recorded_ends"], early["terminal_failures"]) == (33, 33, 11)
    assert (late["starts"], late["recorded_ends"], late["terminal_failures"]) == (30, 26, 16)
    assert late["starts_without_end"] == 4
    assert not any("rate limit" in k or "cooldown" in k for d in (early, late) for k in d["failure_counts"])
    assert sum(not r["strict"]["complete"] for r in pairs.values()) == 4
    # These controls are not additional before/strict pairs.
    controls = doc["controls"]
    rate, timeout = controls["rate_limit"], controls["no_reset"]
    assert rate["n"] == 1 and not rate["complete"]
    assert rate["status"] == {"A": "entry rate limited", "B": "entry on cooldown", "C": "entry on cooldown"}
    assert timeout["n"] == 6 and timeout["end"] == 20 and timeout["status"]["C"] == "exit quote timed out"
    assert controls["duplicate"]["status"] == controls["hard_leg_limit"]["status"]
    assert controls["duplicate"]["status"]["A"] == "entry unavailable"
    failed = doc["failed_experiments"]
    assert len(failed) == 5 and all("before" not in r for r in failed.values())
    missed = failed["missed_rate_limit"]
    for trace in missed.values():
        _validate(trace)
    assert missed["strict"]["n"] == 3 and missed["strict"]["complete"] == []
    assert missed["strict"]["status"]["B"] == "entry rate limited"
    assert missed["strict"]["status"]["C"] == "entry on cooldown"
    assert not any(e[0] == "C" for e in missed["strict"]["calls"])
    assert missed["reserve"]["n"] == 4 and missed["reserve"]["complete"] == ["C"]
    return {
        "paired_scenarios": len(pairs), "matched": rows, "before": early, "strict": late,
        "before_only_by_candidate": dict(lost), "strict_only_by_candidate": dict(gained),
        "scheduling_candidates_C": lost["C"], "C_exit_deadline": 4, "C_entry_bridge": 2,
        "exclude_directly_changed_A": "warm_nonfinite",
        "strict_empty_scenarios": 4, "strict_start_count_change": {"more": 3, "equal": 1, "fewer": 2},
        "separate_controls": {
            "rate_limit": {"starts": rate["n"], "cooldown_skips": 2, "pairs": 0},
            "no_reset": {"starts": timeout["n"], "deadline": timeout["end"], "pairs": len(timeout["complete"])},
            "missed_rate_limit": {"strict_starts": 3, "reserve_starts": 4,
                                  "strict_pairs": 0, "reserve_pairs": 1, "strict_C_started": False},
        },
        "not_disclosed": ["response bodies", "HTTP status codes", "retry-after values",
                          "post-deadline outcomes", "independent candidate eligibility"],
        "next_trace_boundaries": [
            "Separate no request, rate-limit response, cooldown skip, missing body and unfinished request.",
            "Record launch and completion around the per-leg and batch deadlines, preserving terminal failures.",
            "Hold each candidate and leg response fixed across policies. Compare starts per scenario and identity.",
            "Keep strict validation and charge eligibility separate from a completed quote pair.",
        ],
        "scope": "Synthetic summaries only. A missing end time does not prove absence of a body or a particular HTTP code.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, ensure_ascii=True))
