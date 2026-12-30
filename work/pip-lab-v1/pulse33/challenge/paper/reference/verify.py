"""Synthetic only, exact rational arithmetic on finite decimal inputs. No packets or imports from Pip."""
import json
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
MICRO = 10**6


def pin(path, digest):
    assert sha256(path.read_bytes()).hexdigest() == digest, path.name


def decimal_floor(ask, target):
    # Intentionally fragile negative control. The quotient rounds before the floor.
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.rounding = ROUND_HALF_EVEN
        qty = (Decimal(target) / Decimal(ask)).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
        return int(qty * MICRO)


def opening(ask, target, depth, bp, available, cap=None):
    px, goal, cash = F(ask), F(target), F(available)
    assert px > 0 and goal >= 0 and cash >= 0 and type(depth) is int and depth >= 0
    quantity = min((goal * MICRO) // px, depth * MICRO)
    gross = F(quantity, MICRO) * px
    cost = gross * F(bp, 10000)
    debit = gross + cost
    assert gross <= goal and quantity <= depth*MICRO
    assert quantity == depth*MICRO or gross + px/MICRO > goal
    # Strict quantity-order model. A submitted notional would be a separate assumption.
    state = ("no_depth" if not depth else "below_minimum" if gross < 1 else
             "cap" if cap is not None and debit > F(cap) else "cash" if debit > cash else "funded")
    booked = debit if state == "funded" else 0
    return state, quantity, gross, cost, cash - booked


def in_price_domain(value):
    # Independent transcription of the pinned iex.value domain. No parser or packet access.
    px = Decimal(str(value))
    return px.is_finite() and Decimal(".000001") <= px <= 10_000_000 and px.as_tuple().exponent >= -10


def notional_dollar(ask, bp, cap, depth=1):
    # The uncapped study requests a dollar amount, not a precomputed share count.
    qty = F(1, 1) / F(ask)
    cost = qty * F(ask) * (1 + F(bp, 10000))
    if qty > depth or cost > min(8, F(cap)):
        return F(0), F(8)
    return qty, 8 - cost


def verify():
    pin(HERE / "Plan.md", "cffe17f29ba3de9e545931d01c0861fadd1184bf60bb6156cb4c68d67179e41f")
    pin(HERE / "Boundaries.md", "cec61773150466b35dfd94c439e6e4c7fde8adf8411ec32c0b5f147cc38532ae")
    plan = HERE.parents[2] / "operator/paper/Plan.md"
    pin(plan, "ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030")
    pin(HERE.parent / "Plan.md", "59e05cc8b881561d0b0d04e6f32fe49c887d6cd87e23f4c1b45f00930bccb9b6")
    pin(HERE / "Admissible.md", "03f4f85e9b81f2aa69ba54b36d2e5604b98ab193ba47b067ba58a08afa21632a")
    pin(plan.parents[1] / "iex.py", "5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6")
    # Retain the first exploratory counterexample and challenge a second scale.
    old = "100." + "0"*60 + "1"
    assert opening(old, 3900, 40, 20, 40000)[1] == 38999999
    assert decimal_floor(old, 3900) == 39000000
    asks = ("649." + "9"*61, "650", "650." + "0"*60 + "1")
    exact = [opening(px, 3900, 7, 5, 40000)[1] for px in asks]
    rounded = [decimal_floor(px, 3900) for px in asks]
    assert exact == [6000000, 6000000, 5999999] and rounded == [6000000]*3
    assert F(rounded[-1], MICRO) * F(asks[-1]) > 3900
    assert float(asks[-1]) == float(asks[0]) == 650.0
    assert not any(in_price_domain(x) for x in (old, asks[0], asks[2]))
    realistic = ("649.9999999999", "650", "650.0000000001")
    assert all(in_price_domain(x) for x in realistic)
    actual_grid = [opening(px, 3900, 7, 5, 40000)[1] for px in realistic]
    assert actual_grid == [decimal_floor(px, 3900) for px in realistic] == exact
    typed = "3900000.0000000001"
    assert in_price_domain(typed) and in_price_domain(float(typed))
    assert opening(typed, 3900, 7, 5, 40000)[1] == decimal_floor(typed, 3900) == 999
    assert opening(str(float(typed)), 3900, 7, 5, 40000)[1] == 1000
    assert F(1000, MICRO)*F(typed) > 3900

    evidence = {}
    for bp, small_debit, full_idle, cropped_idle in (
        (5, "1.0005", "36098.05", "36748.375"), (20, "1.002", "36092.20", "36743.50"),
    ):
        for px, units in zip(asks + realistic, exact + actual_grid, strict=True):
            assert opening(px, 3900, 7, bp, 40000)[:2] == ("funded", units)
            assert opening(px, 3900, 5, bp, 40000)[:2] == ("funded", 5000000)
        assert opening("650", 3900, 5, bp, 40000)[-1] == F(cropped_idle)
        state, qty, gross, fees, idle = opening("650", 3900, 7, bp, 40000)
        assert (state, qty, gross, idle) == ("funded", 6000000, 3900, F(full_idle))
        assert idle + fees + gross == 40000
        needed = gross + fees
        assert opening("650", 3900, 7, bp, needed)[-1] == 0
        assert opening("650", 3900, 7, bp, needed - F(1,100))[0] == "cash"
        # No adverse rounding of the monetary debit itself. Ceiling only describes
        # the minimum whole-cent budget that will cover the exact debit.
        debit = F(small_debit)
        for balance, expected in ((1, "cash"), ("1.01", "funded"), (debit, "funded"),
                                  (debit-F(1,10**61), "cash")):
            status, q, g, fee, residual = opening("2", 1, 1, bp, balance)
            assert (status, q, g, g + fee) == (expected, 500000, 1, debit)
            assert residual == F(balance) - (debit if expected == "funded" else 0)
        assert ceil(100 * debit) == 101
        capped = opening("2", 1, 1, bp, 8, "0.80")
        assert capped[0] == "cap" and capped[-1] == 8
        assert opening("2", 1, 1, bp, 8, 1)[0] == "cap"
        assert opening("2", 1, 1, bp, 8, debit)[0] == "funded"
        assert opening("2", "0.80", 1, bp, 8)[0] == "below_minimum"
        assert opening("2", 1, 1, bp, 8)[-1] == 8 - debit
        assert opening("1", 3900, 1, bp, 40000)[0] == "funded"
        assert opening("0.99", 3900, 1, bp, 40000)[0] == "below_minimum"
        assert opening("650", 3900, 0, bp, 40000)[0] == "no_depth"
        small = opening("3", 1, 1, bp, 8)
        assert small[:3] == ("below_minimum", 333333, F("0.999999")) and small[-1] == 8
        assert F(333334, MICRO)*3 == F("1.000002")
        assert notional_dollar("3", bp, "0.80") == (0, 8)
        assert notional_dollar("3", bp, 8) == (F(1, 3), 8-debit)
        assert notional_dollar("0.50", bp, 8, depth=1) == (0, 8)
        assert notional_dollar("0.50", bp, 8, depth=2) == (2, 8-debit)
        evidence[str(bp)] = dict(uncapped_one_dollar_debit=small_debit,
            uncapped_idle_usd=str(Decimal(8) - Decimal(small_debit)), full_idle_usd=full_idle,
            depth_five_idle_usd=cropped_idle, cent_budget_needed=101, capped_idle_usd="8.00")
    return dict(research_only=True, orders=0, real_packets=0, costs_bp=evidence,
                admissible_microshares=actual_grid, displayed_five_microshares=5000000,
                math_only=dict(exact_microshares=exact, premature_rounding_microshares=rounded),
                hypothetical_float_coercion=dict(decimal_microshares=999, via_float_microshares=1000),
                capped_purchase_possible=False, one_dollar_at_three_quantity_gross="0.999999",
                one_dollar_notional_at_three_shares="1/3")


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
