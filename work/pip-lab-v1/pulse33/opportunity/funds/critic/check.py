"""Exercise the session classifier with synthetic clocks. No live quotes."""
from collections import Counter
from datetime import datetime
from itertools import combinations_with_replacement
import json
from pathlib import Path
from runpy import run_path

SOURCE = Path(__file__).resolve().parents[1] / "session.py"


def epoch_ns(value):
    seconds, _, fraction = value[:-1].partition(".")
    elapsed = datetime.fromisoformat(seconds) - datetime(2026, 12, 30)
    return int(elapsed.total_seconds()) * 10**9 + int((fraction + "000000000")[:9])


def challenge(classify):
    states = Counter()
    rejects = Counter()

    def expect(event, received, review, state):
        answer = classify(event, received, review)
        assert type(answer) is dict and answer["state"] == state, (event, received, review, answer)
        assert answer["official_close"] is False and answer["tradable"] is False
        assert answer["feed_delay_ns"] is None and answer["freshness_verified"] is False
        assert answer["research_only"] is True and answer["orders"] == 0
        for field, at in (("event_age_at_receipt_ns", received), ("event_age_ns", review)):
            assert type(answer[field]) is int and answer[field] == epoch_ns(at) - epoch_ns(event)
        for name, end in (("regular_open_utc", "T14:30:00Z"), ("regular_end_utc", "T21:00:00Z")):
            assert answer[name] == (None if state == "outside_scope" else event[:10] + end)
        states[state] += 1

    def refuse(category, args):
        try:
            classify(*args)
        except ValueError:
            rejects[category] += 1
        else:
            raise AssertionError((category, args))

    # Explicitly ordered independent points, including one nanosecond on each side.
    for day, next_day in (("2026-12-30", "2026-12-31"), ("2026-12-31", "2027-01-01")):
        timeline = [day + "T" + t + "Z" for t in (
            "14:29:59.999999999", "14:30:00", "14:30:00.000000001",
            "20:59:59.999999998", "20:59:59.999999999", "21:00:00",
            "21:00:00.000000001", "23:59:59.999999999")]
        timeline += [next_day + "T00:00:00Z", next_day + "T15:00:00Z"]
        for i, j, k in combinations_with_replacement(range(len(timeline)), 3):
            if i >= 8:
                continue
            if i == 5:
                state = "at_close"
            elif i in (0, 6, 7):
                state = "outside_regular"
            elif j >= 5:
                state = "late_receipt"
            elif k >= 5:
                state = "session_ended"
            else:
                state = "same_regular_session"
            expect(timeline[i], timeline[j], timeline[k], state)
        for a, b in zip(timeline, timeline[1:]):
            refuse("time_order", (b, a, b))
            refuse("time_order", (a, b, a))
        for digits in range(1, 10):
            t = day + "T14:30:00.1" + "0" * (digits - 1) + "Z"
            u = day + "T14:30:00.100000000Z"
            expect(t, u, t, "same_regular_session")
            c = day + "T21:00:00." + "0" * digits + "Z"
            expect(c, c, c, "at_close")
    for event in ("2026-07-17T20:00:00Z", "2026-11-30T21:00:00Z",
                  "2026-12-29T16:00:00Z", "2027-01-01T15:00:00Z",
                  "2027-01-04T21:00:00Z"):
        expect(event, event, "2027-01-05T00:00:00Z", "outside_scope")
    canonical = "2026-12-30T16:00:00Z"
    for bad in (None, False, 1, {}, [], b"2026-12-30T16:00:00Z", "", " " + canonical,
                canonical + "\n", canonical.lower(), canonical[:-1], canonical[:-1] + "+00:00",
                "2026-12-30 16:00:00Z", "20261230T160000Z", "2026-12-30T16:00Z",
                "2026-12-30T16:00:00.Z", "2026-12-30T16:00:00,1Z",
                "2026-12-30T16:00:00.0000000000Z", "2026-12-30T16:00:00.１２Z",
                "２０２６-12-30T16:00:00Z", "2026-12-30T24:00:00Z",
                "2026-12-31T23:59:60Z", "2026-02-29T16:00:00Z", "0000-12-30T16:00:00Z"):
        for i in range(3):
            args = ["2026-01-01T00:00:00Z", canonical, "2027-01-01T00:00:00Z"]
            args[i] = bad
            refuse("malformed", args)
    assert len(states) == 6 and states.total() == 473 and rejects.total() == 108
    return {"classified": states.total(), "states": dict(states),
            "rejected": rejects.total(), "reasons": dict(rejects)}


def run():
    return challenge(run_path(str(SOURCE))["classify"])


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
