"""Parsed public summaries only. No collector imports, file discovery or polling."""

from math import isfinite

FIRST, LAST = 17738, 17749
TARGET = tuple(range(FIRST, LAST + 1))
PUBLICATION = 1798599990.5401664


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(t):
    require(type(t) in (int, float) and 0 < t < 10**11 and isfinite(t), "invalid UTC seconds")
    return t


def count(n):
    require(type(n) is int and n >= 0, "invalid count")
    return n


def check(first, ready, screens):
    """Two parsed receipt dicts and ordered list[dict] of observed screens."""
    require(type(first) is dict and type(ready) is dict and type(screens) is list, "receipt shape")
    require(len(screens) <= len(TARGET), "more than twelve screens")
    require(count(first.get("cycle")) == count(ready.get("cycle")) ==
            count(ready.get("first_observed_cycle")) == FIRST, "first cycle changed")
    require(stamp(first.get("published")) == PUBLICATION <= stamp(first.get("at"))
            <= stamp(ready.get("at")), "first publication or readiness chronology")
    require(ready.get("watch_only") is True and ready.get("independent_readiness") is True,
            "readiness scope")
    baseline, ballots = first.get("counts"), first.get("vote_counts")
    require(type(baseline) is dict and type(ballots) is list and ready.get("ballots") == ballots
            and len(ballots) == count(baseline.get("candidates")) and all(count(v) <= 12 for v in ballots),
            "first ballots")
    seen, worker_shortfalls = [], []
    previous = 0
    for row in screens:
        require(type(row) is dict and type(row.get("counts")) is dict, "screen shape")
        c = count(row.get("cycle"))
        require(c in TARGET, "out-of-window cycle")
        require(not seen or seen[-1] < c, "duplicate or reversed cycle")
        at = stamp(row.get("at"))
        require(at > previous and (at == PUBLICATION if c == FIRST else at > PUBLICATION),
                "publication mismatch or reversal")
        counts = row["counts"]
        # Observer ceil(t * 1000) is its own later clock, not First.at.
        require(count(counts.get("now_ms")) >= at * 1000, "screen observed before publication")
        if count(counts.get("workers")) != 12:
            worker_shortfalls.append(c)
        if c == FIRST:
            for name in ("candidates", "reports", "requested", "complete", "omissions"):
                require(counts.get(name) == baseline.get(name) and name in baseline and name in counts,
                        "first screen " + name)
            for name in ("failed", "skipped"):
                require(count(row.get(name)) == count(first.get(name)), "first screen " + name)
            summary = row.get("row_counts")
            require(type(summary) is dict and count(summary.get("approved")) == count(first.get("approved"))
                    and count(summary.get("ballots")) == sum(ballots), "first screen ballot summary")
        seen.append(c)
        previous = at
    missing = [c for c in TARGET if c not in seen]
    last_seen = seen[-1] if seen else FIRST - 1
    return {"first": FIRST, "last": LAST, "target_count": len(TARGET), "observed": len(seen),
            "first_count": seen.count(FIRST), "missing": missing,
            "interior_or_leading_gaps": [c for c in missing if c < last_seen],
            "unobserved_tail": [c for c in missing if c > last_seen],
            "complete_sequence": not missing, "worker_count_discrepancies": worker_shortfalls,
            "generation_independently_proven": False}


def synthetic():
    """Fixtures for chronology only. No observed cycles or release credit."""
    counts = dict(candidates=1, reports=1, requested=0, complete=0, workers=12, omissions=0)
    first = dict(cycle=FIRST, at=PUBLICATION + .1, published=PUBLICATION, counts=counts.copy(),
                 vote_counts=[12], failed=0, skipped=1, approved=0)
    ready = dict(cycle=FIRST, first_observed_cycle=FIRST, at=PUBLICATION + .2, ballots=[12],
                 independent_readiness=True, watch_only=True)
    rows = []
    for i, c in enumerate(TARGET):
        t = PUBLICATION + 20 * i
        rows.append(dict(cycle=c, at=t, counts=dict(counts, now_ms=int(t * 1000) + 750),
                         row_counts=dict(approved=0, ballots=12), failed=0, skipped=1))
    return first, ready, rows


def negative_control():
    """Retain the failed rule that accepts twelve different cycle numbers."""
    f, r, rows = synthetic()
    missing = rows[:5] + rows[6:]
    replacement = dict(rows[-1], cycle=LAST + 1, at=rows[-1]["at"] + 20,
                       counts=dict(rows[-1]["counts"], now_ms=rows[-1]["counts"]["now_ms"] + 20000))
    rolled = missing + [replacement]
    naive = len({row["cycle"] for row in rolled}) == 12
    result = check(f, r, missing)
    require(naive and result["missing"] == [FIRST + 5] and not result["complete_sequence"],
            "negative control did not expose gap")
    try:
        check(f, r, rolled)
    except ValueError as error:
        require(str(error) == "out-of-window cycle", "wrong rejection")
    else:
        raise AssertionError("replacement accepted")
    return {"naive_complete": naive, "fixed_missing": result["missing"], "replacement_rejected": True}


if __name__ == "__main__":
    print(negative_control())
