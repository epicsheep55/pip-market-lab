"""In-memory timing counterexamples. No scanner, system clocks or requests."""

from collections import Counter
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
NS = 1_000_000_000
# Adjacent integers at this offset collapse when rounded to binary64.
ORIGIN = (1 << 54) + 8000


def require(ok, case):
    if not ok:
        raise AssertionError(case)


def pair(source, fixture):
    s, legs = fixture(source, "exit", "accepted", "unused")
    legs[0].update(at_ns=ORIGIN, end_ns=ORIGIN + NS)
    legs[1].update(minimum=9, end=112, at_ns=ORIGIN + 2 * NS, end_ns=ORIGIN + 12 * NS)
    s.update(quote_full=True, quote_coverage=True, quote_status="Two-way quote checked",
             quote_at=100, exit_quote_at=102, status_quote_at=100, status_exit_quote_at=102,
             quote_pool=s["pool"], quote_mint_in_scope=s["asset"],
             entry_quote_raw=500000, tokens_quote_raw=17, return_quote_raw=9,
             review_at=160, published_at=160, observed_at=160,
             review_ns=ORIGIN + 60 * NS, published_ns=ORIGIN + 60 * NS,
             observed_ns=ORIGIN + 60 * NS)
    return s, legs


def guard_checks():
    # These are the actual pinned age guards. They sample headers and EOF only.
    # An earlier header gate outranks a simulated negative body interval.
    g = run_path(str(HERE / "check.py"))
    scope, guards, _, _ = g["definitions"]()
    cases = [
        (9, -1, "age_over_limit"), (8, -1, "clock_invalid"),
        (8, 0, "guards_only"), (8, 1, "transfer_expired"),
    ]
    for age, elapsed, expected in cases:
        _, reason, detail = g["exercise"](scope, guards, age=age, elapsed=elapsed)
        require(reason == expected and detail is None, "header/EOF precedence")
    return len(cases)


def check():
    d = run_path(str(HERE.parent / "diagnostic.py"))
    fixture = run_path(str(HERE / "bound.py"))["fixture"]
    receipt, extract, invalid = d["receipt"], d["extract"], d["invalid"]()
    counts = Counter(guard_cases=guard_checks())
    for source in ("build", "order"):
        scan, legs = pair(source, fixture)
        exact = receipt(scan, legs)
        require(exact["pair_fresh_at_review"] and exact["fresh_at_observation"], "inclusive boundary")
        counts["exact_12_and_60"] += 1
        # Every adjacent inequality is challenged independently, including
        # crossing legs and presentation after a completed review.
        for index, key, before in ((0, "end_ns", 0), (1, "at_ns", 1), (1, "end_ns", 2),
                                   (2, "review_ns", 12), (2, "published_ns", 60),
                                   (2, "observed_ns", 60)):
            s, events = pair(source, fixture)
            (events + [s])[index][key] = ORIGIN + before * NS - 1
            require(receipt(s, events) == invalid, "one ns rollback " + key)
            counts["adjacent_rollbacks_rejected"] += 1
        for location in ("entry", "exit"):
            s, events = pair(source, fixture)
            row = events[0 if location == "entry" else 1]
            row["end"] = row["at"] - 1e-9
            require(receipt(s, events) == invalid, "wall rollback " + location)
            counts["wall_rollbacks_rejected"] += 1
        for changed in ("end_ns", "review_ns"):
            s, events = pair(source, fixture)
            if changed == "end_ns":
                events[1]["end_ns"] += 1
            else:
                s.update({k: s[k] + 1 for k in ("review_ns", "published_ns", "observed_ns")})
            require(extract(s, events)["pair_fresh_at_review"], "wall-only control")
            require(receipt(s, events) == invalid, "hidden overrun " + changed)
            counts["wall_only_false_fresh"] += 1
        for changes in ({"published_ns": scan["published_ns"] + 1, "observed_ns": scan["observed_ns"] + 1},
                        {"observed_ns": scan["observed_ns"] + 1},
                        {"published_at": 160.001, "observed_at": 160.001}, {"observed_at": 160.001}):
            out = receipt(dict(scan, **changes), legs)
            require(out["pair_fresh_at_review"] and not out["fresh_at_observation"], "late presentation")
            counts["review_only_after_delay"] += 1
        for values in ({"review_at": 160.001, "published_at": 160.001, "observed_at": 160.001},
                       {"published_at": 159.999}, {"observed_at": 159.999}):
            require(receipt(dict(scan, **values), legs) == invalid, "wall conflict")
            counts["wall_conflicts_rejected"] += 1
        cleared, accepted = fixture(source, "exit", "accepted", "expired round trip")
        cleared.update(review_at=115, published_at=116, observed_at=117,
                       review_ns=ORIGIN+15*NS, published_ns=ORIGIN+16*NS, observed_ns=ORIGIN+17*NS)
        accepted[0].update(at_ns=ORIGIN, end_ns=ORIGIN+NS)
        accepted[1].update(at_ns=ORIGIN+2*NS, end_ns=ORIGIN+12*NS+1, end=112.001, minimum=9)
        require(receipt(cleared, accepted)["result"] == "expired", "consistent pair expiry")
        for edit in ({"end": 112}, {"end_ns": ORIGIN + 12*NS}):
            mismatch = [accepted[0], dict(accepted[1], **edit)]
            require(receipt(cleared, mismatch) == invalid, "inconsistent pair expiry")
            counts["pair_expiry_conflicts"] += 1
        stale = dict(scan, quote_full=True, quote_coverage=False, quote_status="Entry quote expired or missing",
                     status_quote_at=None, status_exit_quote_at=None, review_at=160.001,
                     published_at=161, observed_at=162, review_ns=ORIGIN+60*NS+1,
                     published_ns=ORIGIN+61*NS, observed_ns=ORIGIN+62*NS)
        require(receipt(stale, legs)["result"] == "expired", "consistent review expiry")
        counts["consistent_expiries"] += 2
        for edit in ({"review_ns": ORIGIN + 60*NS}, {"review_at": 160}):
            require(receipt(dict(stale, **edit), legs) == invalid, "inconsistent review expiry")
            counts["review_expiry_conflicts"] += 1
        for malformed in (None, False, float(ORIGIN + 60*NS)):
            require(receipt(dict(scan, observed_ns=malformed), legs) == invalid, "clock type")
            counts["invalid_tick_types"] += 1
        # Retained adverse cases from the wall-only comparison. No second
        # request can fix a mismatched clock or a label from another route.
        raw, events = fixture(source, "exit", "accepted", "expired market evidence")
        events[1]["minimum"] = 9
        market = extract(raw, events)
        require(market["result"] == ("expired" if source == "build" else "invalid"), "market source")
        counts["market_label_checks"] += 1
        events[0].update(at=1, end=1)
        events[1].update(at=2, end=3)
        aged = dict(raw, quote_status="Entry quote expired or missing", quote_full=True,
                    quote_at=1, exit_quote_at=2, quote_pool=raw["pool"], quote_mint_in_scope=raw["asset"],
                    entry_quote_raw=500000, tokens_quote_raw=17, return_quote_raw=9)
        require(extract(aged, events)["result"] == "expired", "valid aged history")
        require(extract(dict(aged, quote_at=True), events) == invalid, "boolean timestamp")
        counts["aged_boolean_rejected"] += 1
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
