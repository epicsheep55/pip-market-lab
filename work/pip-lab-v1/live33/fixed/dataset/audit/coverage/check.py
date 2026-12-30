"""Synthetic global dispatch audit. No application, network, market inputs or scores."""

from collections import Counter
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[2]
GAP = 2_100_000
ORIGIN = 2**54 + 123


def require(ok, why):
    if not ok:
        raise ValueError(why)


def fixture():
    path = ROOT / "field/collector.py"
    require(sha256(path.read_bytes()).hexdigest() ==
            "205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e", "collector changed")
    Pair = run_path(str(path))["Pair"]
    cases = {1: "pair", 3: "pair", 4: "entry_refused", 5: "sale_refused", 6: "sale_preflight",
             8: "sale_refused", 9: "entry_refused", 10: "pair"}
    tick = 10_000_000
    cycles, details, calls = [], [], []

    def stamp(us):
        return us, ORIGIN + us * 1000

    def record(kind):
        us, ns = stamp(tick)
        calls.append(dict(position=position, slot=int(kind != "price"), kind=kind, us=us, ns=ns))

    for position, arm in enumerate("ABBABAABABBA", 1):
        cycle = dict(position=position, screen_us=tick-250000, review_us=tick, rows=[])
        cycles.append(cycle)
        if position not in cases:
            tick += GAP
            continue
        case = cases[position]
        method, bps = ("order", 74) if arm == "A" else ("build", 75)
        if position in (3, 9):
            record("price")
            tick += GAP
        minimum = 1000000 - 100*bps
        begin = stamp(tick - 100000)
        trace = Pair(method, 500000, *begin)
        trace.start("entry", method, bps, 500000, *stamp(tick))
        record("entry")
        n = 1
        if case == "entry_refused":
            result = trace.fail(case, "entry_split_refused")
        else:
            trace.receive("entry", 500000, 1000000, minimum, *stamp(tick + 100000))
            if case == "sale_preflight":
                result = trace.fail("sale_refused", "exit_setup")
            else:
                tick += GAP
                trace.start("sale", method, bps, minimum, *stamp(tick))
                record("sale")
                n = 2
                if case == "sale_refused":
                    result = trace.fail(case, "exit_split_refused")
                else:
                    trace.receive("sale", minimum, 500000, 500000 - 50*bps, *stamp(tick + 100000))
                    result = trace.finish(*stamp(tick + 200000), True, True)
        cycle["rows"].append(dict(slot=1, coin=position, pool=100+position, amount=500000,
                                  selected=True, started=False, preflight=True, attempt=result))
        cycle["review_us"] = tick + 300000
        details.append(dict(position=position, slot=1, measures=trace.measures(), dispatches=n,
                            begin_ns=begin[1], finish_ns=stamp(tick+200000)[1],
                            review_ns=stamp(cycle["review_us"])[1]))
        if case == "pair" and method == "order":
            details[-1].update(entry_bps=74, sale_bps=74)
        tick += GAP
    return cycles, details, calls


def paced(rows):
    return all(min(Fraction(b["us"] - a["us"], 10**6), Fraction(b["ns"] - a["ns"], 10**9))
               >= Fraction(21, 10) for a, b in zip(rows, rows[1:]))


def neighboring_slots(packet):
    # Two adjacent original entry refusals in the same occupied screen.
    # Their timestamps stay ordered when only the slot labels are swapped.
    cycles, details, calls = deepcopy(packet)
    cycle = cycles[3]
    second = deepcopy(cycle["rows"][0])
    second.update(slot=2, coin=44, pool=144)
    cycle["rows"].append(second)
    i = next(i for i, r in enumerate(calls) if r["position"] == 4)
    j = next(j for j, d in enumerate(details) if d["position"] == 4)
    # Insert enough time before the next cycle without changing any later
    # outcomes. The first entry starts earlier in a spare interval.
    # Shift the preceding cycles back by one dispatch gap.
    for earlier in cycles[:3]:
        earlier["screen_us"] -= GAP
        earlier["review_us"] -= GAP
        for r in earlier["rows"]:
            for field in ("begin_us", "buy_us", "sale_us", "finish_us"):
                r["attempt"][field] -= GAP
    for d in details[:j]:
        for field in ("begin_ns", "finish_ns", "review_ns"):
            d[field] -= 1000 * GAP
        for leg in d["measures"].values():
            for field in ("dispatch_us", "receipt_us"):
                leg[field] -= GAP
            for field in ("dispatch_ns", "receipt_ns"):
                leg[field] -= 1000 * GAP
    for r in calls[:i]:
        r["us"] -= GAP
        r["ns"] -= 1000 * GAP
    cycle["screen_us"] -= GAP
    calls.insert(i + 1, dict(calls[i], slot=2))
    calls[i]["us"] -= GAP
    calls[i]["ns"] -= 1000 * GAP
    details.insert(j + 1, dict(details[j], slot=2))
    for field in ("begin_ns", "finish_ns"):
        details[j][field] -= 1000 * GAP
    return cycles, details, calls


def mutations(packet):
    def index(p, kind):
        return next(i for i, row in enumerate(packet[2]) if (row["position"], row["kind"]) == (p, kind))

    # Defect size is one tick on a single clock. The other clock stays exact.
    for label, pos, event in (("price_to_entry", 9, "entry"), ("after_entry_refusal", 5, "entry"),
                              ("after_sale_refusal", 6, "entry"), ("refusal_to_price", 9, "price"),
                              ("within_refused_pair", 5, "sale")):
        for scale in ("us", "ns"):
            mutated = deepcopy(packet)
            requests = mutated[2]
            requests[index(pos, event)][scale] -= 1
            require(not paced(requests), "spacing oracle")
            yield label + "_" + scale, mutated
    for label, pos, kind, edit in (
        ("relabel_sale", 5, "sale", {"kind": "entry"}),
        ("relabel_price", 9, "price", {"slot": 1, "kind": "entry"}),
        ("wrong_round", 5, "entry", {"position": 4}),
        ("wrong_slot", 8, "sale", {"slot": 2}),
        ("sale_before_entry", 8, "entry", {"kind": "sale"}),
        ("price_as_candidate", 3, "price", {"slot": 1}),
        ("bool_as_slot", 4, "entry", {"slot": True}),
        ("bool_as_price", 9, "price", {"slot": False}),
    ):
        mutated = deepcopy(packet)
        mutated[2][index(pos, kind)].update(edit)
        yield label, mutated
    for pos, event in ((4, "entry"), (5, "sale"), (6, "entry"), (10, "sale")):
        mutated = deepcopy(packet)
        del mutated[2][index(pos, event)]
        yield f"missing_{pos}_{event}", mutated
    for pos, event in ((3, "entry"), (4, "entry"), (8, "sale"), (9, "price")):
        mutated = deepcopy(packet)
        i = index(pos, event)
        mutated[2].insert(i, dict(mutated[2][i]))
        yield f"extra_{pos}_{event}", mutated
    for label, pos, first, second in (("reverse_route", 5, "entry", "sale"),
                                       ("reverse_price", 9, "price", "entry")):
        mutated = deepcopy(packet)
        calls = mutated[2]
        i, j = index(pos, first), index(pos, second)
        calls[i], calls[j] = calls[j], calls[i]
        yield label, mutated
    # Same timestamps, opposite request identity, still spaced exactly.
    mutated = deepcopy(packet)
    calls = mutated[2]
    i, j = index(9, "price"), index(9, "entry")
    calls[i].update(slot=1, kind="entry")
    calls[j].update(slot=0, kind="price")
    require(paced(calls), "order test must isolate reclassification")
    yield "price_after_entry", mutated
    mutated = deepcopy(packet)
    cycles, _, calls = mutated
    cycles[1].update(review_us=cycles[1]["screen_us"])
    i = index(3, "price")
    calls.insert(i, dict(calls[i], us=calls[i]["us"] - GAP, ns=calls[i]["ns"] - 1000 * GAP))
    cycles[2].update(screen_us=calls[i]["us"] - 1)
    require(paced(calls), "extra price must stay spaced")
    yield "second_price_spaced", mutated
    for delta, label in ((1, "price_before_screen"), (0, "price_at_screen")):
        mutated = deepcopy(packet)
        mutated[0][2]["screen_us"] = mutated[2][index(3, "price")]["us"] + delta
        yield label, mutated
    mutated = deepcopy(packet)
    mutated[0][6].update(rows=None, screen_us=None, review_us=None)
    yield "new_assignments_after_gap", mutated
    for reason in ("entry_split_refused", "split_refused", "exit_split_refused"):
        mutated = deepcopy(packet)
        mutated[0][5]["rows"][0]["attempt"].update(reason=reason)
        yield "no_sale_dispatch_" + reason, mutated
    mutated = deepcopy(packet)
    measures = mutated[1][0]["measures"]
    del mutated[1][0]["entry_bps"]
    # Exactly one unit outside the nearest valid tolerance, with lot intact.
    measures["entry"]["minimum"] -= 1
    measures["sale"]["amount"] -= 1
    yield "order_missing_tolerance_impossible_minimum", mutated


def incomplete(packet):
    gap = deepcopy(packet)
    gap[0][10].update(screen_us=None, review_us=None, rows=None)
    yield "missing_cycle", gap
    for key in ("entry_bps", "sale_bps"):
        partial = deepcopy(packet)
        del partial[1][0][key]
        yield "order_tolerance", partial
    partial = deepcopy(packet)
    del partial[1][3]["dispatches"]
    yield "failure_dispatch_count", partial


def check(audit):
    packet = fixture()
    require(paced(packet[2]), "invalid control timeline")
    result = audit(*deepcopy(packet))
    require(result["ok"] is True and result["complete"] is True, "control rejected")
    counts = Counter(controls=1, reference_dispatches=len(packet[2]))
    for reason, partial in incomplete(packet):
        result = audit(*partial)
        require(result["ok"] is True and reason in result["unknown"] and not result["complete"],
                "unresolved evidence should withhold completeness for " + reason)
        counts["gap_withheld" if reason == "missing_cycle" else "detail_withheld"] += 1
    after = deepcopy(packet)
    after[0][2]["screen_us"] = next(r["us"] for r in after[2] if r["kind"] == "price") - 1
    require(audit(*after)["complete"], "price one microsecond after screen")
    counts["controls"] += 1
    neighbors = neighboring_slots(packet)
    require(paced(neighbors[2]) and audit(*deepcopy(neighbors))["complete"], "same-cycle control")
    counts["controls"] += 1
    drift = deepcopy(neighbors)
    reviews = [d for d in drift[1] if d["position"] == 4]
    require(len(reviews) == 2 and reviews[0]["review_ns"] == reviews[1]["review_ns"],
            "same cycle must share its review")
    reviews[0]["review_ns"] -= 1
    require(not audit(*drift)["ok"], "conflicting cycle reviews passed")
    counts["same_cycle_review_conflict"] = 1
    for row in neighbors[2]:
        if row["position"] == 4:
            row["slot"] = 3 - row["slot"]
    require(paced(neighbors[2]) and not audit(*neighbors)["ok"], "slot reversal passed")
    counts["same_cycle_reversal"] = 1
    for name, mutated in mutations(packet):
        result = audit(*mutated)
        require(result["ok"] is False and result["errors"], "missed " + name)
        counts["rejected_mutations"] += 1
        if name.endswith(("_ns", "_us")):
            counts["one_tick"] += 1
    return dict(sorted(counts.items()))
