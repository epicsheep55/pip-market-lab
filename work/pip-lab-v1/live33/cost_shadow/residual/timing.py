"""Standalone synthetic mark-clock and paired-timing audit."""
from decimal import Decimal as D


def cases():
    m = dict(source="Kraken", sol=D("100"), usdc=D("1"), received=990, server=990, age=0)
    q = dict(complete=True, entry_raw=500000, returned=490000,
             entry_at=992, exit_at=998, rate=D("1"))
    current = dict(m, received=1000, server=1000)
    instant = dict(q, entry_at=1000, exit_at=1000)
    both, only, neither = (True, True), (True, False), (False, False)
    yield "example", 1000, m, q, both
    yield "mark_only", 1000, m, None, only
    yield "pair_only", 1000, None, q, neither
    yield "neither", 1000, None, None, neither
    yield "same_instant", 1000, current, instant, both
    yield "skew_5", 1000, dict(current, server=1005), instant, both
    yield "skew_6_at_receipt", 1000, dict(m, server=996), q, neither
    yield "date_30_at_receipt", 1000, dict(current, server=970), instant, both
    yield "date_31_at_receipt", 1000, dict(current, server=969), instant, neither
    yield "date_30_at_use", 1000, dict(m, server=970), q, both
    yield "date_31_at_use", 1000, dict(m, server=969), q, neither
    yield "negative_age", 1000, dict(m, age=-1), q, neither
    yield "age_header_30", 1000, dict(current, age=30), instant, both
    yield "age_header_31", 1000, dict(current, age=31), instant, neither
    yield "cache_30_at_use", 1000, dict(m, age=20), q, both
    yield "cache_31_at_use", 1000, dict(m, age=21), q, neither
    yield "max_not_sum", 1000, dict(m, age=20, server=970), q, both
    yield "future_receipt", 1000, dict(current, received=1001), instant, neither
    yield "received_at_entry", 1000, dict(m, received=992), q, both
    yield "received_one_second_late", 1000, dict(m, received=993), q, only
    yield "received_after_exit", 1000, current, q, only
    yield "age_30", 1020, m, q, both
    yield "age_31", 1021, m, q, neither
    old = dict(m, received=970, server=970)
    yield "oldest_match", 1000, old, dict(q, entry_at=970, exit_at=982), both
    yield "gap_12", 1000, old, dict(q, entry_at=988, exit_at=1000), both
    yield "gap_13", 1000, old, dict(q, entry_at=987, exit_at=1000), only
    yield "reversed", 1000, m, dict(q, exit_at=991), only
    yield "future_exit", 1000, m, dict(q, exit_at=1001), only
    yield "future_pair", 1000, m, dict(q, entry_at=1001, exit_at=1001), only
    # A valid mark received by entry restricts matched entry age to <=30 s.
    # Neither case can isolate the standalone route cutoff.
    yield "unsynced_60", 1000, m, dict(q, entry_at=940, exit_at=946), only
    yield "unsynced_61", 1000, m, dict(q, entry_at=939, exit_at=945), only
    yield "changed_rate", 1000, m, dict(q, rate=D("1.0001")), only
    yield "same_rate", 1000, m, dict(q, rate=D("1.0000")), both
    yield "incomplete", 1000, m, dict(q, complete=False), only
    yield "different_size", 1000, m, dict(q, entry_raw=499999), only
    yield "unknown_source", 1000, dict(m, source="unknown"), q, neither
    for key in ("received", "server", "age"):
        yield "missing_" + key, 1000, {k: v for k, v in m.items() if k != key}, q, neither
        yield "bad_" + key, 1000, dict(m, **{key: "invalid"}), q, neither
    for key in ("entry_at", "exit_at"):
        yield "missing_" + key, 1000, m, {k: v for k, v in q.items() if k != key}, only
        yield "bad_" + key, 1000, m, dict(q, **{key: "invalid"}), only
    for now in (0, -1, 1000.0, None):
        yield "invalid_now_" + str(now), now, m, q, neither


def audit(shadow):
    seen, failures = set(), []
    counts = {"both": 0, "mark_only": 0, "neither": 0}
    for name, now, mark, pair, expected in cases():
        if name in seen:
            raise AssertionError("duplicate fixture " + name)
        seen.add(name)
        try:
            result = shadow(now, pair=pair and pair.copy(), mark=mark and mark.copy(), deposit=None)
            got = result["mark"], result["pair"]
            if (got[0] is not expected[0] or got[1] is not expected[1]
                    or not isinstance(result["estimates"], dict)):
                failures.append((name, expected, got))
                continue
            counts["both" if got[1] else "mark_only" if got[0] else "neither"] += 1
        except Exception as error:
            failures.append((name, expected, type(error).__name__))
    if failures:
        raise AssertionError(failures)
    return {"passed": len(seen), **counts}


if __name__ == "__main__":
    from pathlib import Path
    from runpy import run_path
    print(audit(run_path(str(Path(__file__).resolve().parents[1] / "estimate.py"))["shadow"]))
