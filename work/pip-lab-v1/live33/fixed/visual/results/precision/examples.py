"""Invented neutral reader inputs. No captures, files, external calls or clock reads."""

START = 1_700_000_000_000_000
MINUTE = 60_000_000
ARMS = "ABBA" "BAAB" "ABBA"


def _blank():
    cycles = []
    for position in range(1, 13):
        stamp = START + MINUTE * (position - 1)
        cycles.append(dict(position=position, screen_us=stamp, review_us=stamp + 15_000_000, rows=[]))
    return dict(start_us=START, until_us=START + 12 * MINUTE, cycles=cycles)


def _add(study, position, coin, cents, event=None, *, minimum=None, selected=True,
         preflight=True, started=False):
    cycle = study["cycles"][position - 1]
    slot = len(cycle["rows"]) + 1
    amount = cents * 10_000
    attempt = None
    if event:
        method, bps = ("order", 74) if ARMS[position - 1] == "A" else ("build", 75)
        attempt = dict(method=method, bps=bps, amount=amount, event=event, reason="demo_" + event)
        if event == "pair":
            begin = cycle["screen_us"] + 1_000_000
            attempt.update(begin_us=begin, buy_us=begin + 1_000_000, sale_us=begin + 4_000_000,
                           finish_us=begin + 5_000_000, batch_us=5_000_000, pair_us=4_000_000,
                           minimum=minimum, exact_lot=True, checks_ok=True, fresh_now=position == 12)
    cycle["rows"].append(dict(slot=slot, coin=coin, pool=100 * position + slot,
                              amount=amount, selected=selected, preflight=preflight,
                              started=started, attempt=attempt))


def examples():
    """Return two independent, fresh JSON-compatible objects, keyed by display name."""
    mixed = _blank()
    _add(mixed, 1, 1, 50, "entry_refused")
    _add(mixed, 1, 2, 75, preflight=False)
    _add(mixed, 1, 3, 50, selected=False)
    _add(mixed, 2, 4, 50, "sale_refused")
    _add(mixed, 2, 5, 82, "unsupported")
    _add(mixed, 2, 6, 75, preflight=None)
    _add(mixed, 3, 1, 82)  # Same coin, new pool and size. Still a repeat.
    _add(mixed, 3, 7, 50, "timeout")
    _add(mixed, 3, 8, 75, started=True)
    _add(mixed, 4, 9, 50, "pair", minimum=485000)
    _add(mixed, 5, 10, 75, "aborted")
    _add(mixed, 5, 2, 50)  # A prior denied preflight also reserved its coin.
    _add(mixed, 6, 11, 82, "expired")
    _add(mixed, 6, 12, 50, "invalid")
    # The seventh position was observed empty.
    _add(mixed, 8, 13, 75, "pair", minimum=742501)
    _add(mixed, 9, 14, 50)  # Assigned, but no outcome arrived.
    _add(mixed, 10, 15, 50, "pair", minimum=499999)
    _add(mixed, 11, 16, 75, "timeout")
    _add(mixed, 12, 17, 50, "pair", minimum=510001)

    missing = _blank()
    _add(missing, 1, 1, 50)  # A missing outcome stays in the denominator.
    _add(missing, 2, 2, 75, preflight=False)
    # Position 3 is empty. Position 4 is missing, so position 5 cannot replace it.
    _add(missing, 5, 3, 50)
    for i in (4, 6, 7, 8, 9, 10, 11, 12):
        missing["cycles"][i - 1].update(screen_us=None, review_us=None, rows=None)
    return {"mixed": mixed, "missing": missing}
