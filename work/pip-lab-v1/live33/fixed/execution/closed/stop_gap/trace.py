"""PIP485. Read only the sealed release and its six outputs. No application imports."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

STUDY = Path(__file__).resolve().parents[3] / "operator" / "study"
SEAL = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
NAMES = ("Research", "Round1", "Round2", "Round3", "Detail", "Observations")


def _sealed():
    content = (STUDY / "Seals.json").read_bytes()
    assert sha256(content).hexdigest() == SEAL
    seals = json.loads(content)
    assert set(seals) == {name + ".json" for name in NAMES}
    files = []
    for name in NAMES:
        filename = name + ".json"
        raw = (STUDY / "one" / filename).read_bytes()
        assert sha256(raw).hexdigest() == seals[filename]
        files.append(json.loads(raw))
    plan, *rounds, ledger, observations = files
    assert sha256((STUDY / "release.py").read_bytes()).hexdigest() == plan["code"]
    assert plan["scheduled"] == list("ABBABAABABBA")
    assert ledger["authorization"] is False and ledger["halt"] is None
    assert not ledger["guard"] and not ledger["problems"]
    assert all(plan[k] == observations[k] for k in ("start_us", "until_us"))
    cycles, requests, previous = [], [], seals["Research.json"]
    for n, part in enumerate(rounds, 1):
        assert part["previous"] == previous and part["halt"] is None
        block = list(range(4*n-3, 4*n+1))
        assert [c["position"] for c in part["cycles"]] == block
        assert all(r["position"] in block for r in part["requests"])
        cycles.extend(part["cycles"])
        requests.extend(part["requests"])
        previous = seals[f"Round{n}.json"]
    assert previous == ledger["terminal"]
    assert cycles == observations["cycles"] and requests == ledger["requests"]
    return plan, ledger, cycles, requests


def _index(records):
    keyed = {(row["position"], row["slot"]): row for row in records}
    assert len(keyed) == len(records)
    return keyed


def check():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    plan, ledger, cycles, requests = _sealed()
    details, diagnostics = (_index(ledger[k]) for k in ("details", "diagnostics"))
    slots = {(p, s) for p in range(1, 13) for s in range(1, 4)}
    assert set(details) == set(diagnostics) == slots
    # release.py:327-360 records all provider counters but lists only Jupiter requests.
    # Every status bin equals its corresponding count. HTTP 200 is inferred per request.
    counts = ledger["counts"]
    assert ledger["statuses"] == {kind + "_200": n for kind, n in counts.items()}
    kinds = Counter(r["kind"] for r in requests)
    assert set(kinds) <= {"entry", "sale", "price"}
    assert all(kinds[k] == counts.get(k, 0) for k in ("price", "entry", "sale"))
    assert all((r["slot"] == 0) == (r["kind"] == "price") for r in requests)
    gaps = [min((b["us"]-a["us"])*1000, b["ns"]-a["ns"]) for a, b in zip(requests, requests[1:])]
    assert min(gaps) >= 2_125_000_000
    # A second dispatch would need its own direction. Do not collapse repeats into a dict.
    legs = [r for r in requests if r["kind"] != "price"]
    assert all(r["kind"] == "entry" for r in legs)
    sent = _index(legs)
    assigned, safety, seen, seen_pools = [], [], set(), set()
    by_method, selected, outcomes = Counter(), Counter(), Counter()
    states = Counter()
    for cycle, screen in zip(cycles, ledger["screens"], strict=True):
        p = cycle["position"]
        assert p == screen["position"]
        h = screen["health"]
        states[h["state"]] += 1
        assert h["slots"] == "1,2,3" and h["ranked"] == 3
        assert [row["slot"] for row in cycle["rows"]] == [1, 2, 3]
        assert plan["start_us"] <= cycle["screen_us"] <= cycle["review_us"] < plan["until_us"]
        group = [r for r in requests if r["position"] == p]
        assert all(cycle["screen_us"] <= r["us"] <= cycle["review_us"] for r in group)
        # release.py:475-477, 541-551 fix method, requested bps and direction.
        method, bps = {"A": ("order", 74), "B": ("build", 75)}[plan["scheduled"][p-1]]
        for row in cycle["rows"]:
            key = p, row["slot"]
            d, meta = details[key], diagnostics[key]
            assert row["selected"] is True and row["started"] is False
            # release.py:710-718 initializes started=False before pricing. Actual
            # dispatch requires both detail.dispatches and the positional request.
            repeat = row["coin"] in seen
            seen.add(row["coin"])
            seen_pools.add(row["pool"])
            selected[method] += 1
            assert d["measures"] is None
            trial = row["attempt"]
            reason = meta["reason"]
            outcomes[reason] += 1
            if trial is None:
                assert key not in sent and d["dispatches"] == 0
                if repeat:
                    assert reason == "repeat" and row["preflight"] is None
                else:
                    assert reason == "safety_refused" and row["preflight"] is False
                    safety.append(dict(position=p, slot=key[1], flags=meta["rug"]))
                continue
            assert not repeat and row["preflight"] is True and reason == "assigned"
            assert all(meta["flags"][k] is True for k in (
                "report", "safety", "mint", "usd_mark", "rate", "migration",
                "macro", "tape_checked", "recent_sale"))
            assert d["dispatches"] == 1 and key in sent
            assert d["begin_ns"] <= sent[key]["ns"] <= d["finish_ns"] <= d["review_ns"]
            assert (trial["method"], trial["bps"], trial["amount"]) == (method, bps, row["amount"])
            assert trial["event"] == "entry_refused" and trial["reason"].startswith("entry_")
            by_method[method] += 1
            assigned.append(dict(position=p, slot=key[1], method=method, requested_bps=bps,
                                 raw_usdc=row["amount"], direction="USDC_to_token",
                                 http_inferred=200, event=trial["event"], first_refusal=trial["reason"]))
    assert [(a["position"], a["slot"]) for a in assigned] == list(sent)
    assert outcomes["assigned"] == len(assigned) == sum(d["dispatches"] for d in details.values())
    assert len(seen) == len(assigned) + len(safety)
    assert len(assigned) + len(safety) + outcomes["repeat"] == len(slots)
    return dict(sealed_files=len(NAMES), rounds=3, screens=dict(states), selected=len(slots),
                first_appearances=len(seen), distinct_pools=len(seen_pools),
                outcomes=dict(outcomes), selected_by_schedule=dict(selected),
                assigned_by_method=dict(by_method), provider_http_200=sum(counts.values()),
                jupiter_requests=len(requests), price_positions=[r["position"] for r in requests
                                                                if r["kind"] == "price"],
                entry_dispatches=kinds["entry"], sale_dispatches=kinds["sale"],
                tape_reads=counts["sales"], pairs=0, min_jupiter_gap_ns=min(gaps),
                attempts=assigned, unassigned_safety=safety,
                first_refusals=dict(Counter(a["first_refusal"] for a in assigned)),
                limits="HTTP statuses are aggregate. The first recorded refusal cannot establish a finer cause.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
