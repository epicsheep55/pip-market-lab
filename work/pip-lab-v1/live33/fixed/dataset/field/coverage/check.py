"""Timing-only oracle for synthetic clock pairs. No study allocation or scoring."""

from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
from runpy import run_path

US, NS = 1_000_000, 1_000_000_000
BASE = (1_800_000_000 * US, 2**54 + 9876)
GAP = Fraction(21, 10)


def at(us, delta_ns=0):
    return BASE[0] + us, BASE[1] + 1000 * us + delta_ns


def elapsed(later, earlier):
    return tuple(Fraction(t - s, scale) for t, s, scale in zip(later, earlier, (US, NS), strict=True))


def oracle(begin, buy, sale, finish, review, previous=None):
    """Use rational seconds for both clocks, without rounding nanoseconds."""
    timeline = [begin, buy, sale, finish, review]
    if any(min(elapsed(b, a)) < 0 for a, b in zip(timeline, timeline[1:])):
        return "clock"
    if min(elapsed(sale, buy)) < GAP or (previous and min(elapsed(buy, previous)) < GAP):
        return "spacing"
    if max(elapsed(finish, begin)) >= 20 or max(elapsed(finish, buy)) > 12:
        return "expired"
    if max(elapsed(review, buy)) > 60:
        return "review_expired"
    return "pair"


def need(ok, case):
    if not ok:
        raise AssertionError(case)


def rejected(operation, case):
    try:
        operation()
    except ValueError:
        return
    raise AssertionError(case)


def boundaries():
    # purchase, sale, completion offsets from queue inception in UTC us plus
    # explicitly chosen independent monotonic perturbations in integer ns.
    for name, buy, sale, end, expected in [
        ("gap_exact", at(US), at(3_100_000), at(4*US), "pair"),
        ("gap_minus_ns", at(US), at(3_100_000, -1), at(4*US), "spacing"),
        ("gap_minus_us", at(US), at(3_099_999, 1000), at(4*US), "spacing"),
        ("pair_exact", at(2*US), at(5*US), at(14*US), "pair"),
        ("pair_plus_ns", at(2*US), at(5*US), at(14*US, 1), "expired"),
        ("pair_plus_us", at(2*US), at(5*US), at(14*US+1, -1000), "expired"),
        ("batch_minus_ns", at(9*US), at(12*US), at(20*US-1, 999), "pair"),
        ("batch_exact", at(9*US), at(12*US), at(20*US), "expired"),
        ("batch_utc_only", at(9*US), at(12*US), at(20*US, -1), "expired"),
        ("batch_mono_only", at(9*US), at(12*US), at(20*US-1, 1000), "expired"),
    ]:
        need(oracle(BASE, buy, sale, end, end) == expected, name + " oracle")
        yield name, buy, sale, end, expected


def quantization():
    """Exhibit opposite errors from deciding solely on rounded projections."""
    failures = {}
    for name, ns, predicate in [
        ("spacing", 2_100_000_000 - 1, lambda t: t >= GAP),
        ("queue", 20*NS - 1, lambda t: t < 20),
        ("pair", 12*NS + 1, lambda t: t <= 12),
        ("review", 60*NS + 1, lambda t: t <= 60),
    ]:
        exact = predicate(Fraction(ns, NS))
        floor = predicate(Fraction(ns // 1000, US))
        ceiling = predicate(Fraction((ns + 999) // 1000, US))
        need(floor != ceiling and exact == (floor if name in ("spacing", "queue") else ceiling),
             "unexpected quantization outcome")
        failures[name] = "floor" if exact != floor else "ceiling"
    return failures


def check():
    Pair = run_path(str(Path(__file__).resolve().parents[1] / "collector.py"))["Pair"]
    counts = Counter()
    counts["lossy_boundary_examples"] = len(quantization())
    amount = 500000
    for method, bps in (("order", 74), ("build", 75)):
        minimum = 1000000 - 100*bps
        reverse = amount - 50*bps
        for name, buy, sale, finish, expected in boundaries():
            trace = Pair(method, amount, *BASE)
            trace.start("entry", method, bps, amount, *buy)
            trace.receive("entry", amount, 1000000, minimum, buy[0]+1, buy[1]+1000)
            start = lambda: trace.start("sale", method, bps, minimum, *sale)
            if expected == "spacing":
                rejected(start, name)
                counts["spacing_rejected"] += 1
                continue
            start()
            trace.receive("sale", minimum, amount, reverse, sale[0]+1, sale[1]+1000)
            result = trace.finish(*finish, True, True)
            need(result["event"] == expected, name)
            if expected == "pair":
                need(type(result["batch_us"]) is int and type(result["pair_us"]) is int
                     and result["batch_us"] < 20*US and 2_100_000 <= result["pair_us"] <= 12*US,
                     "invalid projection")
            counts[expected] += 1

        # Keep dispatch spacing valid during the receipt-to-next-dispatch test.
        # Exactly one clock runs backwards at the selected transition.
        for i in range(1, 6):
            for coordinate in (0, 1):
                times = [list(at(us * US)) for us in (0, 1, 4, 5, 6, 7)]
                times[i][coordinate] = times[i-1][coordinate] - 1
                trace = Pair(method, amount, *times[0])
                actions = (
                    lambda: trace.start("entry", method, bps, amount, *times[1]),
                    lambda: trace.receive("entry", amount, 1000000, minimum, *times[2]),
                    lambda: trace.start("sale", method, bps, minimum, *times[3]),
                    lambda: trace.receive("sale", minimum, amount, reverse, *times[4]),
                    lambda: trace.finish(*times[5], True, True),
                )
                for action in actions[:i-1]:
                    action()
                rejected(actions[i-1], "reversal " + str((i, coordinate)))
                counts["one_tick_reversals_rejected"] += 1

        for side in ("entry", "sale"):
            trace = Pair(method, amount, *BASE)
            prior = at(US)
            trace.start("entry", method, bps, amount, *prior)
            if side == "sale":
                trace.receive("entry", amount, 1000000, minimum, *at(2*US))
                prior = at(4*US)
                trace.start("sale", method, bps, minimum, *prior)
            failed = trace.fail(side + "_refused", "route_refused")
            need(failed["event"] == side + "_refused" and trace.last_dispatch == prior, "lost dispatch")
            counts["refusals_retained"] += 1
            for du, dn in ((2_100_000, 2_100_000_000), (2_100_000, 2_099_999_999),
                           (2_099_999, 2_100_000_000)):
                next_time = prior[0]+du, prior[1]+dn
                following = Pair(method, amount, *prior, previous=trace.last_dispatch)
                dispatch = lambda: following.start("entry", method, bps, amount, *next_time)
                if min(elapsed(next_time, prior)) < GAP:
                    rejected(dispatch, "refused leg erased spacing")
                    counts["post_refusal_gap_rejected"] += 1
                else:
                    dispatch()
                    counts["post_refusal_gap_exact"] += 1

        # A legitimate preflight skip cannot reset an earlier dispatch either.
        skipped = Pair(method, amount, *at(5*US), previous=at(4*US))
        skipped.fail("aborted", "preflight")
        need(skipped.last_dispatch == at(4*US), "skip reset")
        counts["prior_survives_skip"] += 1

        # The reader treats monotonic elapsed beyond the UTC buy-to-review
        # interval as a timing conflict, even when both individual budgets fit.
        trial = Pair(method, amount, *BASE)
        trial.start("entry", method, bps, amount, *at(US))
        trial.receive("entry", amount, 1000000, minimum, *at(2*US))
        trial.start("sale", method, bps, minimum, *at(4*US))
        trial.receive("sale", minimum, amount, reverse, *at(5*US))
        end = at(6*US, 1000)
        projection = trial.finish(*end, True, True)
        need(projection["event"] == "pair" and projection["pair_us"] > end[0]-projection["buy_us"],
             "review cross-clock control")
        counts["external_review_conflicts"] += 1
        # Same completed pair. A monotonic overrun of 1 ns remains invisible
        # if only the serialized UTC clock is tested at review.
        review = at(61*US, 1)
        need(review[0] - projection["buy_us"] == 60*US and
             oracle(BASE, at(US), at(4*US), end, review) == "review_expired",
             "review precision control")
        counts["hidden_review_expiry"] += 1
        # At the exact limit both clocks and the projected duration fit.
        need(oracle(BASE, at(US), at(4*US), end, at(61*US)) == "pair" and
             projection["pair_us"] <= at(61*US)[0] - projection["buy_us"], "review at limit")
        counts["review_exact_limit"] += 1

    # The projection sees only review_us. Show the blind spot independently
    # without pretending Pair.finish observes the later review.
    for review, verdict in [(at(61*US), "pair"), (at(61*US, 1), "review_expired"),
                            (at(61*US+1, -1000), "review_expired"), (at(4*US-1), "clock")]:
        need(oracle(BASE, at(US), at(3_100_000), at(4*US), review) == verdict, "review boundary")
        counts["review_oracle_only"] += 1
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
