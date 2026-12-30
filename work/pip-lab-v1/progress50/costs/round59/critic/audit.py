"""PIP-423 independent synthetic cross-check from aggregate counts and display terms."""
from fractions import Fraction as F
from itertools import product
import json
from math import lcm


STATES = tuple(product((165, 170), ("none", "present", "new")))


def _positive(x):
    assert type(x) is int and x > 0
    return x


def _amounts(a):
    assert _positive(a["principal_micro_usdc"]) == 500_000
    units = int(a["minimum_units"])
    assert str(_positive(units)) == a["minimum_units"]
    histogram = {}
    for value, copies in a["minimum_back_micro_usdc"].items():
        back = int(value)
        assert str(_positive(back)) == value and back not in histogram
        histogram[back] = _positive(copies)
    assert len(histogram) == 2 and sum(histogram.values()) == _positive(a["retained_pairs"])
    assert a["retained_pairs"] + a["withheld_pairs"] == a["completed_pairs"]
    assert a["admissible"] == 0 and a["provisional"] == a["checker_unavailable"] == a["retained_pairs"]
    return units, histogram


def _rates(d):
    assert d["hypothetical"] is True and d["live_authority"] is False
    assert _positive(d["principal"]) == 500_000
    assert _positive(d["entry"]) == _positive(d["exit"]) == 50_000
    assert _positive(d["cap_microdollars"]) == 620_000 and _positive(d["floor_microdollars"]) == 420_000
    usdc, sol = F(d["usdc_usd"]), F(d["sol_usd"])
    assert usdc > 0 and sol > 0
    # Common integer unit for each possible cash leg.
    scale = lcm(usdc.denominator, sol.denominator * 1000)
    lam, token = int(scale * sol / 1000), int(scale * usdc)
    return scale, lam, min(scale, token), max(scale, token)


def _terms(d, rates):
    scale, lam, v, u = rates
    p = d["principal"]
    debit = p * u
    fees = (d["entry"] + d["exit"]) * lam
    rents = {n: _positive(d["rents_lamports"][str(n)]) for n in (165, 170)}
    states = {}
    for r in d["rows"]:
        key = r["size"], r["bridge"]
        assert key in STATES and key not in states
        rent = rents[key[0]] + (rents[165] if key[1] == "new" else 0)
        assert _positive(r["rent"]) == rent
        states[key] = rent
        total = debit + (rent + d["entry"]) * lam
        closing = d["exit"] * lam
        margin100 = 97*p*v - 100*closing - 85*total
        assert r["best_margin_floor_microdollars"] == margin100 // (100 * scale)
        for field, bound, multiplier in (
            ("need95", 19*debit + 20*fees, 20*v),
            ("recover_locked", total + closing, v),
            ("recover_released", debit + fees, v),
        ):
            n = _positive(r[field])
            assert (n - 1)*multiplier < bound <= n*multiplier, field
        base_ok = p*v >= 420_000*scale and total <= 620_000*scale
        if base_ok and margin100 > 0:
            needed = _positive(r["required"])
            assert needed >= r["need95"] and 20*(needed*v - closing) > 17*total
            assert needed == r["need95"] or 20*((needed-1)*v - closing) <= 17*total
        else:
            assert r["required"] is None
        free = (p*v >= 420_000*scale and debit + rent*lam <= 620_000*scale
                and 97*p*v > 85*(debit + rent*lam))
        assert r["free_possible"] is free
    assert states.keys() == set(STATES)
    return states


def _verify(row, rates, units, copies, rent):
    scale, lam, v, u = rates
    p, back = 500_000, _positive(row["back"])
    for k, value in dict(principal=p, units=units, copies=copies, rent=rent,
                         entry=50_000, exit=50_000).items():
        assert _positive(row[k]) == value, k
    debit, credit = p*u, back*v
    leg = 50_000*lam
    spent = debit + rent*lam + leg
    sale = credit - leg
    immediate = sale - spent
    released = immediate + rent*lam
    assert released == credit - debit - 2*leg
    # Direct mark in hundredths of the common unit, to preserve a strict tie.
    room = min(100*credit, 97*p*v) - 100*leg - 85*spent
    checks = dict(fits=spent <= 620_000*scale and p*v >= 420_000*scale,
                  passes95=20*(credit - 2*leg) >= 19*debit,
                  opening=room > 0, clipped=100*credit > 97*p*v,
                  token_loss_pct=F(100*(p-back), p), loss_pct=F(-100*released, debit),
                  margin=F(room, 100*scale), immediate=F(immediate, scale), released=F(released, scale))
    for k, value in checks.items():
        assert type(row[k]) is type(value) and row[k] == value, (k, row[k], value)

    # A deposit return adds cash only at the later cutoff. Test the reported
    # whole-lamport boundaries and each adjacent excluded amount directly.
    low = row["min_return"]
    if low is None:
        assert released < 0, "full release already sufficient"
    else:
        assert type(low) is int and 0 <= low <= rent
        assert immediate + low*lam >= 0 and (low == 0 or immediate + (low-1)*lam < 0)
    for key, threshold in (("close_max", 0), ("close_gain_max", 1)):
        amount = row[key]
        if amount is None:
            assert released < threshold, key
        else:
            assert type(amount) is int and amount >= 0
            assert released - amount*lam >= threshold > released - (amount+1)*lam, key


def _audit(aggregate, display, rows):
    units, copies = _amounts(aggregate)
    rates = _rates(display)
    states = _terms(display, rates)
    covered = set()
    for row in rows:
        state = _positive(row["size"]), row["bridge"]
        key = _positive(row["back"]), state
        assert key not in covered and state in states and key[0] in copies
        _verify(row, rates, units, copies[key[0]], states[state])
        covered.add(key)
    assert covered == set(product(copies, states))
    return {"cases": len(covered), "setups": len(states), "amounts": len(copies),
            "retained_pairs": sum(copies.values()), "thresholds": 3 * len(covered)}


def check(p, rows):
    a = json.loads((p / "execution/round57/Results.json").read_bytes())["closed_synthetic_batches"]
    d = json.loads((p / "costs/round57/Display.json").read_bytes())
    return _audit(a, d, rows)


def tests():
    """Independent invented controls. No sealed records are read here."""
    rates = (1000, 100, 1000, 1000)
    tie = dict(principal=500_000, units=7, copies=3, back=510_000, rent=500_000,
               entry=50_000, exit=50_000, fits=True, passes95=True, opening=True, clipped=True,
               token_loss_pct=F(-2), loss_pct=F(0), margin=F(8250), immediate=F(-50_000),
               released=F(0), min_return=500_000, close_max=0, close_gain_max=None)
    plus = tie | dict(back=510_001, token_loss_pct=F("-2.0002"), loss_pct=F("-.0002"),
                      immediate=F(-49_999), released=F(1), min_return=499_990,
                      close_max=10, close_gain_max=9)
    equal_mark = tie | dict(back=485_000, token_loss_pct=F(3), loss_pct=F(5), clipped=False,
                            immediate=F(-75_000), released=F(-25_000), min_return=None, close_max=None)
    under = equal_mark | dict(back=484_999, token_loss_pct=F("3.0002"), loss_pct=F("5.0002"),
                              passes95=False, margin=F(8249), immediate=F(-75_001), released=F(-25_001))
    strict = tie | dict(rent=1_000_000, fits=True, opening=False, margin=F(-34_250),
                        immediate=F(-100_000), min_return=1_000_000)
    zero_margin = under | dict(back=476_750, token_loss_pct=F("4.65"), loss_pct=F("6.65"),
                               opening=False, margin=F(0), immediate=F(-83_250), released=F(-33_250))
    for row in (tie, plus, equal_mark, under, strict, zero_margin):
        _verify(row, rates, 7, 3, row["rent"])
    invalid = [tie | {"close_gain_max": 0}, plus | {"min_return": 499_989},
               plus | {"close_max": 9}, plus | {"close_gain_max": 10},
               equal_mark | {"clipped": True}, under | {"passes95": True},
               tie | {"immediate": F(0)}, tie | {"units": 8}, tie | {"copies": 4},
               tie | {"margin": F(8251)}, tie | {"entry": True}, tie | {"min_return": None}]
    for row in invalid:
        try:
            _verify(row, rates, 7, 3, 500_000)
        except AssertionError:
            continue
        raise AssertionError("altered hypothetical accepted")
    aggregate = dict(principal_micro_usdc=500_000, minimum_units="7",
                     minimum_back_micro_usdc={"510000": 3, "510001": 1},
                     retained_pairs=4, completed_pairs=5, withheld_pairs=1,
                     provisional=4, checker_unavailable=4, admissible=0)
    display = dict(principal=500_000, hypothetical=True, live_authority=False,
                   floor_microdollars=420_000, cap_microdollars=620_000, entry=50_000, exit=50_000,
                   usdc_usd="1", sol_usd="100", rents_lamports={"165": 500_000, "170": 500_000},
                   rows=[])
    full = []
    for size, bridge in STATES:
        new = bridge == "new"
        state = dict(size=size, bridge=bridge)
        display["rows"].append(state | dict(
            rent=1_000_000 if new else 500_000, need95=485_000,
            best_margin_floor_microdollars=-34_250 if new else 8250,
            recover_locked=610_000 if new else 560_000, recover_released=510_000,
            free_possible=not new, required=None if new else 485_000))
        full.append((strict if new else tie) | state)
        changes = dict(rent=1_000_000, opening=False, margin=F(-34_250),
                       immediate=F(-99_999), min_return=999_990) if new else {}
        full.append(plus | changes | state | dict(copies=1))
    assert _audit(aggregate, display, full)["cases"] == 12
    for altered in (full[:-1], full[:-1] + [full[0]], full + [full[-1]],
                    [full[0] | {"bridge": "unverified"}] + full[1:]):
        try:
            _audit(aggregate, display, altered)
        except AssertionError:
            continue
        raise AssertionError("invalid membership accepted")
    return 11 + len(invalid)
