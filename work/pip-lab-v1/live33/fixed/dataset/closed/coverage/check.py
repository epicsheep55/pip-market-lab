"""Independent dispatch census for the sealed, entry-refusal-only comparison.

The refusal header retains no receipt. A sampled intermediate receipt, if any,
must fall between the dispatch and refusal ticks. Only the end-to-end interval
is observed. The last finish and review ticks cannot establish real sleep time.
"""

from collections import Counter
from hashlib import sha256
import json


NAMES = ("Research.json", "Round1.json", "Round2.json", "Round3.json",
         "Observations.json", "Detail.json")
SEALS = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
LAYOUT = "ABBABAABABBA"
GAP = 2_125_000


def need(condition, code):
    if not condition:
        raise ValueError(code)


def raw(obj):
    return (json.dumps(obj, sort_keys=True, indent=1, allow_nan=False) + "\n").encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def integer(*values):
    return all(type(t) is int and 0 <= t < 2**64 for t in values)


def evidence(files):
    """Verify every internal link even when testing a reserialized synthetic copy."""
    study, obs, detail = [json.loads(files[k]) for k in (NAMES[0], *NAMES[-2:])]
    need(all(raw(obj) == files[k] for k, obj in zip((NAMES[0], *NAMES[-2:]), (study, obs, detail))),
         "serialization")
    start, end = study["start_us"], study["until_us"]
    need(integer(start, end, study["sealed_us"]) and start == study["sealed_us"] + 5_000_000
         and end-start == 1_800_000_000 and study["scheduled"] == list(LAYOUT)
         and (obs["start_us"], obs["until_us"]) == (start, end), "window")
    cycles, requests = obs["cycles"], detail["requests"]
    need(len(cycles) == 12 and detail["halt"] is None and len(requests) <= 84, "closure")
    prior = digest(files[NAMES[0]])
    for i, name in enumerate(NAMES[1:4]):
        positions = range(4*i+1, 4*i+5)
        expected = dict(previous=prior, halt=None, cycles=cycles[4*i:4*i+4],
                        requests=[r for r in requests if r["position"] in positions])
        need(raw(expected) == files[name], "round")
        prior = digest(files[name])
    need(detail["terminal"] == prior, "terminal")
    return start, end, cycles, detail


def timeline(files):
    start, end, cycles, detail = evidence(files)
    requests = detail["requests"]
    gaps_us, gaps_ns = [], []
    prices, entries = {}, {}
    previous = None
    for event in requests:
        pos, slot, us, ns = [event[k] for k in ("position", "slot", "us", "ns")]
        need(integer(pos, slot, us, ns) and 1 <= pos <= 12, "dispatch")
        c = cycles[pos-1]
        need(c["screen_us"] < us <= c["review_us"] and us-c["screen_us"] < 30_000_000,
             "dispatch window")
        if previous:
            need((pos, slot) > (previous["position"], previous["slot"]), "request order")
            gaps_us.append(us-previous["us"])
            gaps_ns.append(ns-previous["ns"])
            need(gaps_us[-1] >= GAP, "wall spacing")
            need(gaps_ns[-1] >= GAP*1000, "tick spacing")
        if event["kind"] == "price":
            need(slot == 0 and pos not in prices, "price")
            prices[pos] = ns
        else:
            need(event["kind"] == "entry" and 1 <= slot <= 3, "unexpected leg")
            entries[pos, slot] = event
        previous = event

    counts = Counter()
    assigned_methods = Counter()
    times = {k: [] for k in ("cadence_us", "screen_to_review_us", "dispatch_to_finish_ns",
                            "dispatch_to_review_us", "dispatch_to_review_ns", "batch_ns",
                            "finish_to_review_ns", "last_finish_to_review_ns")}
    seen = set()
    cursor = prior_review = prior_review_tick = 0
    for position, cycle in enumerate(cycles, 1):
        screen, review = cycle["screen_us"], cycle["review_us"]
        need(integer(cycle["position"], screen, review) and cycle["position"] == position
             and start <= screen <= review < end and screen > prior_review, "screen order")
        if position > 1:
            times["cadence_us"].append(screen - cycles[position-2]["screen_us"])
        times["screen_to_review_us"].append(review-screen)
        prior_review = review
        if position in prices:
            need(prices[position] >= prior_review_tick, "overlapping cycles")
        batch = shared_review = last_finish = None
        rows = cycle["rows"]
        need(type(rows) is list and len(rows) <= 3, "slots")
        for slot, row in enumerate(rows, 1):
            need(cursor < len(detail["details"]), "missing detail")
            rec = detail["details"][cursor]
            cursor += 1
            need(integer(row["slot"], row["coin"], rec["position"], rec["slot"], rec["dispatches"])
                 and (rec["position"], rec["slot"], row["slot"]) == (position, slot, slot)
                 and row["selected"] is True and row["started"] is False, "slot binding")
            repeat = row["coin"] in seen
            seen.add(row["coin"])
            counts["repeats"] += int(repeat)
            need((repeat and row["preflight"] is None) or
                 (not repeat and type(row["preflight"]) is bool), "first appearance")
            request = entries.pop((position, slot), None)
            need(rec["dispatches"] == int(request is not None) and rec["measures"] is None, "dispatch count")
            attempt = row["attempt"]
            if row["preflight"] is not True:
                need(request is None and attempt is None, "unassigned")
                continue
            need(request is not None and attempt is not None and position in prices, "assignment")
            method, bps = ("order", 74) if LAYOUT[position-1] == "A" else ("build", 75)
            need((attempt["method"], attempt["bps"], attempt["amount"]) == (method, bps, row["amount"])
                 and attempt["event"] == "entry_refused" and attempt["reason"].startswith("entry_"),
                 "refusal")
            assigned_methods[method] += 1
            begin, finish, review_tick = [rec[k] for k in ("begin_ns", "finish_ns", "review_ns")]
            sent = request["ns"]
            need(integer(begin, finish, review_tick) and
                 prices[position] <= begin <= sent <= finish <= review_tick, "refusal clocks")
            if batch is not None:
                need((begin, review_tick) == (batch, shared_review), "shared clocks")
                need(last_finish <= sent, "overlapping attempts")
            batch, shared_review, last_finish = begin, review_tick, finish
            times["batch_ns"].append(finish-begin)
            times["dispatch_to_finish_ns"].append(finish-sent)
            times["dispatch_to_review_us"].append(review-request["us"])
            times["dispatch_to_review_ns"].append(review_tick-sent)
            times["finish_to_review_ns"].append(review_tick-finish)
            need(finish-begin < 20_000_000_000 and finish-sent <= 12_000_000_000
                 and max((review-request["us"])*1000, review_tick-sent) <= 60_000_000_000,
                 "elapsed limits")
        if batch is not None:
            times["last_finish_to_review_ns"].append(shared_review-last_finish)
            prior_review_tick = shared_review
    need(not entries and cursor == len(detail["details"]), "orphan call")
    assigned = sum(assigned_methods.values())
    need(assigned == len(requests)-len(prices) and assigned > 0, "reconciliation")
    times["gap_us"], times["gap_ns"] = gaps_us, gaps_ns
    counts.update(screens=len(cycles), rows=cursor, first_appearances=len(seen),
                  unassigned_first=len(seen)-assigned, price=len(prices), entry=assigned,
                  sale=0, pairs=0, entry_refusals=assigned, retained_receipt_clocks=0,
                  unmeasured_entry_receipts=assigned, unmeasured_price_receipts=len(prices),
                  gaps=len(gaps_ns), gaps_at_tick_limit=gaps_ns.count(GAP*1000),
                  last_review_under_35ms=sum(t < 35_000_000 for t in times["last_finish_to_review_ns"]))
    return dict(counts=dict(counts), assigned=dict(assigned_methods),
                conditional_entry_receipt_delay_ns=[0, max(times["dispatch_to_finish_ns"])],
                ranges={k: [min(v), max(v)] for k, v in times.items()})


def challenges(files):
    """Reserialize copies in memory. Test timing before consulting the external seals."""
    tested = 0
    for defect, expected in (("tick", "tick spacing"), ("wall", "wall spacing"),
                             ("tail", "refusal clocks"), ("shared", "shared clocks"),
                             ("overlap", "overlapping attempts"), ("dispatch", "dispatch count")):
        modified = dict(files)
        detail = json.loads(files["Detail.json"])
        calls = detail["requests"]
        active = [r for r in detail["details"] if r["dispatches"]]
        if defect in ("tick", "wall"):
            a, b = next((a, b) for a, b in zip(calls, calls[1:])
                        if b["ns"]-a["ns"] == GAP*1000 and a["kind"] == "entry")
            if defect == "tick":
                b["ns"] -= 1
            else:
                b["us"] = a["us"] + GAP-1
            # Carry the changed request into the affected block and every successor.
            prior = digest(files[NAMES[0]])
            for index, name in enumerate(NAMES[1:4]):
                block = json.loads(files[name])
                block.update(previous=prior, requests=[r for r in calls
                             if (r["position"]-1)//4 == index])
                modified[name] = raw(block)
                prior = digest(modified[name])
            detail["terminal"] = prior
        elif defect == "tail":
            active[-1]["finish_ns"] = active[-1]["review_ns"] + 1
        elif defect == "shared":
            active[0]["review_ns"] += 1
        elif defect == "overlap":
            active[0]["finish_ns"] = next(r["ns"] for r in calls
                if (r["position"], r["slot"]) == (active[1]["position"], active[1]["slot"])) + 1
        else:
            active[-1]["dispatches"] = 0
        modified["Detail.json"] = raw(detail)
        try:
            timeline(modified)
        except ValueError as error:
            need(error.args == (expected,), "unexpected rejection")
            tested += 1
        else:
            raise ValueError("mutation escaped")
    return tested


def check(files):
    need(type(files) is dict and set(files) == set(NAMES) and
         all(type(v) is bytes and 0 < len(v) <= 512000 for v in files.values()), "inventory")
    need(digest(raw({name: digest(files[name]) for name in NAMES})) == SEALS, "external seals")
    result = timeline(files)
    result["synthetic_rejections"] = challenges(files)
    return result
