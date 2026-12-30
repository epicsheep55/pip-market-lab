"""PIP-437. Synthetic chronology probes. No system time, network or observation files."""
from collections import Counter
from copy import deepcopy


def _change(record, path, value):
    """Make an independent copy so a deliberately bad time never leaks into another probe."""
    new = deepcopy(record)
    parent = new
    for part in path[:-1]:
        parent = parent[part]
    assert path[-1] in parent
    parent[path[-1]] = value
    return new


def check(fixture, inspect):
    """Exercise the selected pair only. All timestamps refer to invented controls."""
    counts = Counter()

    def probe(packet, group, expected=False):
        prior = deepcopy(packet)
        result = inspect(packet)
        assert packet == prior, group
        assert result["matched"] is expected, group
        assert type(result["reasons"]) is list and bool(result["reasons"]) is not expected, group
        assert all(result[k] is False for k in ("trusted", "live_authority", "admissible"))
        assert all(result[k] == 0 for k in ("verified_trades", "official_credit", "calls", "delay_ms"))
        counts[group] += 1

    for n in (1, 2, 3):
        packet = fixture(n)
        visit, record = packet["review"], packet["receipt"]
        origin, review = visit["origin_ms"], visit["review_ms"]
        events = packet["trace"]["events"]
        assert events[0]["start_ms"] == (10 if n == 2 else 0)
        assert review == record["review_ms"]
        for i, side in enumerate(("buy", "sale")):
            leg = record[side]
            assert leg["expires_ms"] is None
            for relative, absolute in (("start_ms", "requested_ms"), ("end_ms", "received_ms")):
                assert origin + events[i][relative] == leg[absolute] <= review
        probe(packet, "original", True)
        probe(deepcopy(packet), "duplicate_untrusted", True)

    a, b = fixture(1), fixture(2)
    origin = a["review"]["origin_ms"]
    review = a["review"]["review_ms"]
    # Keep the receiving snapshot's identities and nine price/quantity fields unchanged.
    for i, side in enumerate(("buy", "sale")):
        leg = a["receipt"][side]
        assert all(leg[k] == b["receipt"][side][k] for k in leg
                   if k not in ("requested_ms", "received_ms"))
        for relative, absolute in (("start_ms", "requested_ms"), ("end_ms", "received_ms")):
            offset = a["trace"]["events"][i][relative]
            wire = ("trace", "events", i, relative)
            reported = ("receipt", side, absolute)
            probe(_change(a, reported, offset), "offset_as_epoch")
            probe(_change(a, wire, leg[absolute]), "epoch_as_offset")
            for delta in (-1, 1):
                probe(_change(a, reported, leg[absolute] + delta), "receipt_drift")
                probe(_change(a, wire, offset + delta), "queue_drift")
            for malformed in (True, None, float(leg[absolute]), str(leg[absolute])):
                probe(_change(a, reported, malformed), "bad_type")
            missing = fixture(1)
            del missing["receipt"][side][absolute]
            probe(missing, "missing_time")
            probe(_change(a, reported, b["receipt"][side][absolute]), "other_snapshot")
        probe(_change(a, ("receipt", side), b["receipt"][side]), "other_snapshot")
        # Even a future expiry is a new unsupported claim when the original expiry is unknown.
        for expiry in (0, review-1, review, review+1, review+60000, False):
            probe(_change(a, ("receipt", side, "expires_ms"), expiry), "expiry")
        missing = fixture(1)
        del missing["receipt"][side]["expires_ms"]
        probe(missing, "missing_time")
        # Rebase another batch's times to this origin. A ten-ms difference still survives.
        rebased = fixture(1)
        for key in ("requested_ms", "received_ms"):
            rebased["receipt"][side][key] = origin + b["receipt"][side][key] - b["review"]["origin_ms"]
        probe(rebased, "rebased_snapshot")

    for key, value in (
        ("origin_ms", 0), ("origin_ms", origin-1), ("origin_ms", origin+1),
        ("migration_ms", review-90001), ("market_ms", review-90001),
        ("migration_ms", a["review"]["market_ms"]+1), ("market_ms", origin+1),
    ):
        probe(_change(a, ("review", key), value), "anchor")
    for shift in (-1, 1, 60001):
        copied = fixture(1)
        copied["receipt"]["review_ms"] += shift
        copied["review"]["review_ms"] += shift
        probe(copied, "copied_review")
    for buy, buy_end, sale, sale_end in (
        (0, -1, 2100, 2200), (0, 2101, 2100, 2200), (0, 100, 2100, 2099),
        (0, 100, 2100, 3001), (2100, 2200, 0, 100), (0, 100, 12001, 12101),
        (-60001, -59901, -57901, -57801), (3001, 3101, 5101, 5201),
    ):
        # Make the queue and receipt agree on the same invalid clock.
        t = fixture(1)
        for i, (side, begin, end) in enumerate((("buy", buy, buy_end), ("sale", sale, sale_end))):
            t["trace"]["events"][i].update(start_ms=begin, end_ms=end)
            t["receipt"][side].update(requested_ms=origin+begin, received_ms=origin+end)
        probe(t, "coherent_bad_clock")

    mixed = fixture(1)
    mixed["receipt"]["sale"]["received_ms"] = b["receipt"]["sale"]["received_ms"]
    mixed["receipt"]["review_ms"] = b["receipt"]["review_ms"]
    probe(mixed, "other_snapshot")
    # A transcription with perfectly preserved durations still cannot establish a new anchor.
    for delta in (-990000, 1):
        moved = fixture(1)
        for section in (moved["review"], moved["receipt"], moved["receipt"]["buy"], moved["receipt"]["sale"]):
            for key in section:
                if key.endswith("_ms") and type(section[key]) is int:
                    section[key] += delta
        probe(moved, "whole_clock_shift")
    matched = counts["original"] + counts["duplicate_untrusted"]
    return dict(tests=counts.total(), matched=matched, held=counts.total()-matched,
                independent_credit=0, groups=dict(sorted(counts.items())))
