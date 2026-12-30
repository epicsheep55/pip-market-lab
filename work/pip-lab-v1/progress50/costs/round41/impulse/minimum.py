"""PIP-370. Invert the stepped constraints before applying any cash ceiling.

References under work/pip-lab-v1: teams/quantity_hold/replay.py:168-192,220-229
and runs/brief29/margin/check.py:fit. Quote increments do not round settlement.
"""
from decimal import Decimal as D, localcontext


def _ceil(amount, step):
    whole, remainder = divmod(amount, step)
    return int(whole) + int(bool(remainder))


def minimum(price, rule, extra):
    """Smallest legal whole lot and all-in cost, or None if no such lot exists."""
    with localcontext(prec=80):
        tick, step = rule["tick"], rule["step"]
        buy = _ceil(price * D("1.001"), tick) * tick
        stress = (buy * D("0.85") * D("0.999") // tick) * tick
        if stress <= 0:
            return None

        # Both tests use the same units. Stress is the lower price, so it
        # binds for both quote floors. The 42-cent floor applies only at entry.
        n = max(1, _ceil(rule["minimum"], step),
                _ceil(D("0.42"), step * buy),
                _ceil(max(rule["min_funds"], rule["quote_min"]), step * stress))
        units = n * step
        gross = units * buy
        # Entry binds for the quote maximum. Larger n only worsens a breach.
        if units > rule["maximum"] or gross > rule["quote_max"]:
            return None
        debit = gross * D("1.001") + D(extra).scaleb(-6)
        return dict(n=n, gross=gross, minimum=debit, first_cent=_ceil(debit, D("0.01")))


def tests():
    base = dict(tick=D(".01"), step=D(".01"), minimum=D(".01"), maximum=D("100"),
                min_funds=D(".1"), quote_min=D(".1"), quote_max=D("100"), quote_step=D(".1"))
    # A .999 close yields 1.00 at entry and .84 stressed. At .42 units the
    # stressed value is .3528. Neither principal nor fees round to quote_step.
    cases = (
        (".999", {}, 0, (42, ".42", ".42042", 43)),
        (".999", {"minimum": ".420001"}, 0, (43, ".43", ".43043", 44)),
        (".999", {"min_funds": ".3528"}, 0, (42, ".42", ".42042", 43)),
        (".999", {"min_funds": ".352801"}, 0, (43, ".43", ".43043", 44)),
        (".999", {"quote_min": ".42"}, 0, (50, ".50", ".5005", 51)),
        (".999", {"quote_min": ".42001"}, 0, (51, ".51", ".51051", 52)),
        (".999", {"maximum": ".42", "quote_max": ".42"}, 0, (42, ".42", ".42042", 43)),
        (".999", {"maximum": ".41999"}, 0, None),
        (".999", {"quote_max": ".41999"}, 0, None),
        (".999", {"min_funds": ".42", "maximum": ".49"}, 0, None),
        (".999", {"quote_min": ".42", "quote_max": ".49"}, 0, None),
        (".009", {}, 0, None),
        ("1", {}, 0, (42, ".4242", ".4246242", 43)),
        (".6186", {"tick": ".0001", "step": "1"}, 0, (1, ".6193", ".6199193", 62)),
        (".6186", {"tick": ".0001", "step": "1"}, 200, (1, ".6193", ".6201193", 63)),
        ("9.99", {"step": "1"}, 0, (1, "10", "10.01", 1001)),
        ("9.99", {"step": "1"}, 200, (1, "10", "10.0102", 1002)),
    )
    for close, updates, fee, expected in cases:
        rule = base | {k: D(v) for k, v in updates.items()}
        result = minimum(D(close), rule, fee)
        if expected is None:
            assert result is None, (close, updates, fee, result)
        else:
            n, gross, debit, cent = expected
            assert result == dict(n=n, gross=D(gross), minimum=D(debit), first_cent=cent), result
            assert type(result["n"]) is type(result["first_cent"]) is int
            assert type(result["gross"]) is type(result["minimum"]) is D
    return len(cases)
