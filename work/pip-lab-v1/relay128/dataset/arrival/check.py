"""PIP-444. Check synthetic publication and receipt timing in UTC epoch seconds."""

import json


def guard(close_second, published, received, decision, asof, max_lag):
    """Require availability at decision and bound receipt delay from the close."""
    fields = (close_second, published, received, decision, asof, max_lag)
    if any(type(value) is not int for value in fields):
        raise ValueError("timestamps and lag must be integer seconds")
    if max_lag < 0:
        raise ValueError("maximum receipt lag must be nonnegative")
    if not close_second <= published <= received <= decision <= asof:
        raise ValueError("close, publication, receipt, decision or cutoff out of order")
    if received - close_second > max_lag:
        raise ValueError("receipt exceeded the permitted delay from close")
    return True


def check():
    """Run without a clock, external data or side effects."""
    accepted = {
        "same_second_zero_lag": (0, 0, 0, 0, 0, 0),
        "received_at_decision": (100, 101, 102, 102, 103, 3),
        "at_limit_later_decision": (100, 102, 105, 200, 200, 5),
    }
    rejected = {
        "published_before_close": (100, 99, 101, 102, 103, 5),
        "received_before_publication": (100, 102, 101, 102, 103, 5),
        "received_after_decision": (100, 100, 102, 101, 103, 5),
        "decision_after_cutoff": (100, 100, 101, 103, 102, 5),
        "one_second_late": (100, 102, 106, 200, 200, 5),
        "stale_at_publication": (100, 200, 200, 201, 202, 5),
        "negative_lag": (100, 100, 100, 100, 100, -1),
    }
    for name, args in accepted.items():
        if guard(*args) is not True:
            raise AssertionError(name)
    def expect_rejection(name, args):
        try:
            guard(*args)
        except ValueError:
            return
        raise AssertionError(f"invalid timing accepted ({name})")

    for name, args in rejected.items():
        expect_rejection(name, args)
    malformed = 0
    for index in range(6):
        for bad in (False, True, 0.0, "0", None, [], {}):
            args = [0] * 6
            args[index] = bad
            expect_rejection(f"field {index} received {bad!r}", args)
            malformed += 1
    return {
        "synthetic": True,
        "accepted": list(accepted),
        "timing_rejections": list(rejected),
        "malformed_rejections": malformed,
        "cases": len(accepted) + len(rejected) + malformed,
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
