"""Independent arithmetic oracle. Synthetic clocks only. No application dependencies."""
from fractions import Fraction as F
from math import inf, nextafter

NS = 1_000_000_000


def numeric(value, lo=0, hi=253402300799):
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError
    return F(str(value))


def clock(sample):
    if type(sample) is not tuple:
        raise ValueError
    wall, ns = sample
    if type(ns) is not int or not 0 <= ns < 2**64:
        raise ValueError
    return numeric(wall, 1), ns


def downward(limit):
    # Preserve the cap for both binary float comparisons and shortest-decimal readers.
    value = float(limit)
    if max(F(value), F(str(value))) > limit:
        value = nextafter(value, -inf)
    return value


def deadline(*, selected, mint=None, price=None, first=None, final=None, observed=None,
             migration=None, entry=None, exit_at=None, prior=None):
    """Return None on ordinary paths or 0 on invalid selected evidence.

    Header tuples contain wall, tick_ns, Age and receipt-time Date age.
    First is the pre-gather quote clock. Final is the review or publication sample.
    Optional prior contains wall, tick_ns and a previously established deadline.
    Identity, cycle and eligibility are separate preconditions.
    """
    if selected is False:
        return None
    if selected is not True:
        return 0
    try:
        start, start_ns = clock(first)
        wall, ns = clock(final)
        obs, mig, begin, end = [numeric(x, 1) for x in (observed, migration, entry, exit_at)]
        if not (max(obs, mig) <= start <= begin <= end <= wall and end-begin <= 12
                and ns >= start_ns):
            return 0
        bounds = [begin + 60, end + 60]
        if prior is not None:
            last, last_ns = clock(prior[:2])
            if len(prior) != 3 or not (end <= last <= wall and start_ns <= last_ns <= ns):
                return 0
            # A later wall advance cannot restore budget already lost to tick drift.
            # A later stall must also spend ticks since the previous cap was observed.
            bounds.append(wall + numeric(prior[2], 1) - last
                          - max(wall-last, F(ns-last_ns, NS)))
        oldest = min(obs, mig)
        elapsed = max(wall-start, F(ns-start_ns, NS))
        if start-oldest > 90:
            return 0
        bounds.append(wall + 90 - (start-oldest) - elapsed)
        for header, ttl in ((mint, 30), (price, 60)):
            at, tick = clock(header[:2])
            age, date = header[2:]
            if type(age) is not int or not 0 <= age <= ttl or not (obs <= at <= start and tick <= start_ns):
                return 0
            initial = max(F(age), numeric(date, 0, ttl))
            before = max(start-at, F(start_ns-tick, NS))
            if initial+before > ttl or at-oldest+before > 90:
                return 0
            elapsed = max(wall-at, F(ns-tick, NS))
            # Preserve the budget demonstrably left when the request was selected.
            elapsed = max(elapsed, before + max(wall-start, F(ns-start_ns, NS)))
            bounds.extend((wall + ttl - initial - elapsed,
                           wall + 90 - (at-oldest) - elapsed))
        return downward(max(F(0), min(bounds)))
    except (ValueError, TypeError, OverflowError, IndexError):
        return 0


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    case = dict(selected=True, observed=990, migration=995, entry=1001, exit_at=1002,
                first=(1000, 10*NS), final=(1004, 14*NS),
                mint=(999, 9*NS, 0, 0), price=(998, 8*NS, 0, 0))

    def run(**updates):
        return deadline(**(case | updates))

    assert run() == 1029 and deadline(selected=False) is None
    assert run(mint=(999, 9*NS, 7, 3)) == 1022
    assert run(mint=(999, 9*NS, 3, 7.25)) == 1021.75
    assert run(price=(998, 8*NS, 40, 4)) == 1018
    assert run(observed=925) == run(migration=925) == 1015
    assert run(migration=925, final=(1004, 16*NS)) == 1013
    assert run(migration=925, mint=(999, 6*NS, 0, 0)) == 1012
    # A later migration is eligible even if both headers predate its completion.
    assert run(migration=999.5) == 1029
    assert run(migration=999.5, price=(998, 2*NS, 0, 0)) == 1029
    assert run(final=(1029, 39*NS)) == 1029
    assert run(final=(1029, 39*NS+1)) < 1029
    assert run(final=(1035, 45*NS)) == 1029 < 1035 < case["entry"]+60
    assert run(final=(1004, 45*NS)) == 998 < 1004
    assert run(final=(1004, 17*NS)) == 1026
    assert run(final=(1010, 18*NS), prior=(1004, 17*NS, 1026)) == 1026
    assert run(final=(1010, 18*NS)) == 1029
    review = run(final=(1004, 10*NS))
    assert review == run(final=(1004, 14*NS)) == 1029
    assert run(final=(1004, 14*NS), prior=(1004, 10*NS, review)) == 1025
    assert run(first=(1000, 12*NS), final=(1004, 14*NS)) == 1027
    for k in case:
        assert run(**{k: None}) == 0
    for update in (dict(price=(998, 8*NS, True, 0)), dict(mint=(999,9*NS,0,-.1)),
                   dict(entry=True), dict(migration=1001), dict(first=(1000, True)),
                   dict(final=(1004, 9*NS)), dict(observed=999), dict(exit_at=1014, final=(1014,24*NS)),
                   dict(final=(1004, 14*NS), prior=(1005, 13*NS, 1026)),
                   dict(prior=(1003, 15*NS, 1026)), dict(mint=(999, 9*NS, 0, inf))):
        assert run(**update) == 0
    epoch = 1_800_000_000
    exact = epoch + 29 - F(1, NS)
    rounded = run(observed=epoch-10, migration=epoch-5, entry=epoch+1, exit_at=epoch+2,
                  mint=(epoch-1,9*NS,0,0), price=(epoch-2,8*NS,0,0),
                  first=(epoch,10*NS), final=(epoch+4,14*NS+1))
    assert F(float(exact)) > exact and max(F(rounded), F(str(rounded))) <= exact
    assert F(nextafter(rounded, inf)) > exact
    return dict(mint_cap=1029, stalled_cap=998, pair_only=1061, rounded=rounded)


if __name__ == "__main__":
    print(verify())
