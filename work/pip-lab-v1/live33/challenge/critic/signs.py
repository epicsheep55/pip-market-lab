"""PIP-470. Build synthetic four-corner accounts from known signed effects.

The fixtures begin with average signal, average execution and interaction,
then construct each balance. No historical result is needed for the oracle.
"""

from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction as F
import json
from pathlib import Path
import runpy


def corners(mean, signal, execution, interaction):
    """Invert the centered two-factor model in KK, KB, BK, BB order."""
    return tuple(mean + s * signal / 2 + e * execution / 2 + s * e * interaction / 4
                 for s in (1, -1) for e in (1, -1))


def decimal_string(number):
    with localcontext() as ctx:
        ctx.prec = 80
        text = format(Decimal(number.numerator) / Decimal(number.denominator), "f")
    assert F(text) == number
    return text


def verify():
    mod = runpy.run_path(str(Path(__file__).resolve().parents[1] / "effects.py"))
    effects, direction = mod["effects"], mod["direction"]
    trials = Counter()

    def check(label, amounts, signal, execution, interaction, strings=False):
        expected = {
            "signal_k": signal + interaction / 2,
            "signal_b": signal - interaction / 2,
            "execution_k": execution + interaction / 2,
            "execution_b": execution - interaction / 2,
            "signal_average": signal,
            "execution_average": execution,
            "interaction": interaction,
            "diagonal": signal + execution,
        }
        result = effects(*(map(decimal_string, amounts) if strings else amounts))
        for field, target in expected.items():
            assert isinstance(result[field], F) and result[field] == target, (label, field)
            sign = "tie" if not target else ("positive" if target > 0 else "negative")
            assert direction(result[field]) == sign
        # Neither path between diagonals may create or lose money. Check the
        # other two corners too, since a transpose can preserve both diagonals.
        kk, kb, bk, bb = amounts
        assert bb + result["signal_b"] == kb and bb + result["execution_b"] == bk
        assert kb + result["execution_k"] == bk + result["signal_k"] == kk
        assert kk - result["diagonal"] == bb
        assert corners(sum(amounts) / 4, result["signal_average"],
                       result["execution_average"], result["interaction"]) == amounts
        trials[label] += 1
        return result

    # Each tuple is (average signal, average execution, interaction) in dollars.
    patterns = {
        "all_equal": ("0", "0", "0"),
        "signal_only": (".06", "0", "0"),
        "execution_only": ("0", "-.08", "0"),
        "interaction_only": ("0", "0", ".16"),
        "opposite_averages": (".05", "-.05", "0"),
        "conditional_tie": (".05", "-.05", ".10"),
        "positive_average_reversal": (".01", ".15", ".08"),
        "both_reverse": ("-.02", ".03", "-.10"),
        "below_display_precision": (".000000000004", ".000000000002", "0"),
        "below_float_resolution": ("1e-21", "-2e-21", "8e-21"),
    }
    original = {}
    for name, params in patterns.items():
        s, e, i = map(F, params)
        grid = corners(F(8), s, e, i)
        kk, kb, bk, bb = grid
        original[name] = check("original", grid, s, e, i)
        check("string_input", grid, s, e, i, strings=True)
        # Transposition exchanges both average effects without changing the
        # interaction. Relabelling just one axis changes the interaction sign.
        check("transpose", (kk, bk, kb, bb), e, s, i)
        check("swap_signal_feeds", (bk, bb, kk, kb), -s, e, -i)
        check("swap_execution_feeds", (kb, kk, bb, bk), s, -e, -i)
        check("swap_both_feeds", (bb, bk, kb, kk), -s, -e, i)
        check("common_translation", tuple(x + F(".037") for x in grid), s, e, i)
        if name == "below_display_precision":
            assert [direction(x - 8) for x in grid] == [
                "positive", "positive", "negative", "negative"]
            assert all(round(x, 4) == 8 and round(x, 2) == 8 for x in grid)
        if name == "below_float_resolution":
            assert all(float(x) == 8.0 for x in grid)

    reverse = original["positive_average_reversal"]
    assert (reverse["signal_k"], reverse["signal_b"], reverse["signal_average"]) == (
        F(".05"), F("-.03"), F(".01"))
    tie = original["conditional_tie"]
    assert tie["signal_b"] == tie["execution_k"] == tie["diagonal"] == 0
    interaction = original["interaction_only"]
    assert interaction["signal_average"] == interaction["execution_average"] == 0
    assert interaction["signal_k"] > 0 > interaction["signal_b"]
    assert interaction["execution_k"] > 0 > interaction["execution_b"]

    # A missing, boolean or approximate balance cannot be a signed zero.
    withheld = 0
    for corner in range(4):
        for invalid in (None, "", "NaN", False, 8.0):
            values = [F(8)] * 4
            values[corner] = invalid
            try:
                effects(*values)
            except (ValueError, TypeError):
                withheld += 1
            else:
                raise AssertionError(("invalid corner accepted", corner, invalid))
    return dict(patterns=len(patterns), synthetic_grids=sum(trials.values()),
                transformations=dict(trials), invalid_grids_withheld=withheld,
                false_display_ties=4, fresh_sales=0, historical_prices_used=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
