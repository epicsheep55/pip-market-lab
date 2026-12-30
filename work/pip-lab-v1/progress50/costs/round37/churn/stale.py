"""Necessary slot and age checks on synthetic records, never a freshness certificate.

References below are to entry_clock/boundary3/scratch. Ages are nonnegative
whole seconds at the check in question (agents/common.py:34-39). All endpoints
are inclusive. Missing represented data fails closed.
"""


def _within(value, maximum):
    return type(value) is int and 0 <= value <= maximum


def accepts(c):
    if type(c) is not dict or type(c.get("measured")) is not bool:
        return False

    # live/rpc.py:329-366 checks each token read against the native slot, then
    # uses the maximum token slot as the aggregate. The other read must also fit.
    if not _within(c.get("balance_lag"), 32):
        return False

    # live/preflight.py:64-77,249-272,304-319. Finalized accounts, blockhash,
    # fee and simulation form a nondecreasing chain under ONE aggregate+80 cap.
    # Two endpoints cannot verify the intervening slots or the separate mint
    # context (live/rpc.py:373-382).
    first, last = c.get("finalized_gap"), c.get("simulation_gap")
    if not (_within(first, 80) and _within(last, 80) and first <= last):
        return False

    # live/session.py:280-288,332,354-385 and live/admission.py:198-204,284.
    # Session observation starts before reads. Slot advancement has its own
    # 30-second clock (live/book.py:22,421-424), not supplied by this fixture.
    if not _within(c.get("observation_age"), 30):
        return False

    # live/exchange.py:208-211,228-241,262-263, live/orders.py:293-302,314,329.
    # Independent price and check start are distinct from the 90-second
    # candidate observation. The price cannot predate that observation.
    # Earlier paired scanner quotes have separate 60s and 12s tests
    # (agents/proof.py:65-69, live/admission.py:284-287).
    quote = c.get("quote_age")
    if not (_within(quote, 30) and _within(c.get("check_age"), 20)):
        return False
    if "candidate_age" in c:
        observed = c["candidate_age"]
        if not _within(observed, 90) or quote > observed:
            return False

    # live/admission.py:268-274 and live/session.py:337-364,422-425,487-489.
    # If measured, bind the same run, cycle, mint and program. The reservation
    # clock starts before measurement. Actual rent must separately fit it.
    return not c["measured"] or (c.get("reservation_match") is True
                                 and _within(c.get("reservation_age"), 30))


def tests():
    c = dict(balance_lag=0, finalized_gap=0, simulation_gap=0, observation_age=0,
             quote_age=0, check_age=0, measured=True, reservation_age=0,
             reservation_match=True)
    count = 0

    def verify(case, expected):
        nonlocal count
        if accepts(case) is not expected:
            raise AssertionError((case, expected))
        count += 1

    verify(c, True)
    verify(dict(c, balance_lag=32, finalized_gap=80, simulation_gap=80,
                observation_age=30, quote_age=30, check_age=20,
                reservation_age=30, candidate_age=90), True)
    verify(dict(c, finalized_gap=0, simulation_gap=80), True)
    verify(dict(c, finalized_gap=1, simulation_gap=0), False)
    verify(dict(c, finalized_gap=80, simulation_gap=81), False)
    for key, maximum in (("balance_lag", 32), ("finalized_gap", 80),
                         ("simulation_gap", 80), ("observation_age", 30),
                         ("quote_age", 30), ("check_age", 20),
                         ("reservation_age", 30), ("candidate_age", 90)):
        for invalid in (-1, maximum + 1, None, False, "0"):
            verify(dict(c, **{key: invalid}), False)
    for key in c:
        verify({k: v for k, v in c.items() if k != key}, False)
    verify(dict(c, candidate_age=30, quote_age=30), True)
    verify(dict(c, candidate_age=29, quote_age=30), False)
    verify(dict(c, reservation_match=False), False)
    verify(dict(c, reservation_match=1), False)
    verify(dict(c, measured=0), False)
    verify(dict(c, measured=False, reservation_match=False, reservation_age=31), True)
    unmeasured = {k: v for k, v in c.items() if not k.startswith("reservation_")}
    verify(dict(unmeasured, measured=False), True)
    return count
