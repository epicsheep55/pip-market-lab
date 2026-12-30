"""Opening-margin controls for a fixed hypothetical principal.

The fee-free and setup-free margins isolate costs. They do not describe
available terms. The signed entry ceiling applies to the strict mark alone.
"""
from fractions import Fraction


def evaluate(c):
    """Return the largest strict entry charge in lamports and margins in microdollars."""
    lamport = c["sol"] * Fraction(1, 1_000)
    opening_cost = Fraction(85, 100) * lamport
    principal = c["principal"]
    mark = Fraction(97, 100) * principal * min(1, c["usdc"])
    basis = Fraction(85, 100) * principal * max(1, c["usdc"])
    gross_margin = mark - basis
    setup_drag = opening_cost * c["rent"]
    sale_drag = lamport * c["exit"]
    fee_drag = opening_cost * c["entry"] + sale_drag
    # M = gross_margin - setup_drag - fee_drag. Removing the bridge
    # changes only the paid deposit, never the fixed sizing reserve.
    bridge = c["rent"] - c["destination"] if c["bridge"] else 0
    bridge_relief = opening_cost * bridge
    strict_limit = (gross_margin - setup_drag - sale_drag) / opening_cost
    # The greatest integer below n/d is floor((n-1)/d), including n <= 0.
    max_entry = (strict_limit.numerator - 1) // strict_limit.denominator
    return dict(max_entry=max_entry,
                fee_relief=opening_cost * (50_000 - 21_000),
                bridge_relief=bridge_relief,
                no_bridge_margin=gross_margin - setup_drag - fee_drag + bridge_relief,
                no_fee_margin=gross_margin - setup_drag,
                no_setup_margin=gross_margin - fee_drag)


def tests():
    """Count synthetic rows with independently checked controls and boundaries."""
    # At $1,000 per SOL a lamport is one microdollar. The first row has
    # 78,033 before expenses, 10,183 of setup drag, and 67,850 of fee drag.
    base = dict(principal=650_275, sol=Fraction(1_000), usdc=Fraction(1),
                rent=11_980, destination=8_000, both=11_980, bridge=1,
                entry=21_000, exit=50_000)
    cases = (
        (base, 20_999),
        (dict(base, entry=50_000), 20_999),
        (dict(base, rent=8_000, bridge=0), 24_979),
        (dict(base, rent=32_980, destination=32_980, both=40_000, bridge=0), -1),
        (dict(base, rent=32_981, destination=32_981, both=40_000, bridge=0), -2),
        (dict(base, rent=32_979, destination=32_979, both=40_000, bridge=0), 0),
        (dict(base, principal=650_276), 21_000),
        (dict(base, principal=500_000, sol=Fraction(125, 2), usdc=Fraction(99, 100),
              destination=300_000, rent=800_000, both=800_000), 179_294),
        (dict(base, principal=500_000, sol=Fraction(125, 2), usdc=Fraction(101, 100),
              destination=300_000, rent=800_000, both=800_000), 190_588),
    )
    for index, (c, expected) in enumerate(cases):
        result = evaluate(c)
        # Independent direct inequality scaled by 100,000. Avoid dividing by
        # the entry coefficient or reusing the evaluator's ceiling formula.
        p = c["principal"]
        valued = p * c["usdc"]

        def scaled(entry, sale, rent):
            return (97_000 * min(p, valued) - 85_000 * max(p, valued)
                    - c["sol"] * (100 * sale + 85 * (entry + rent)))

        limit = result["max_entry"]
        assert type(limit) is int and limit == expected, index
        assert scaled(limit, c["exit"], c["rent"]) > 0, index
        assert scaled(limit + 1, c["exit"], c["rent"]) <= 0, index
        current = scaled(c["entry"], c["exit"], c["rent"])
        without_bridge = scaled(c["entry"], c["exit"], c["destination"])
        cheaper = scaled(21_000, c["exit"], c["rent"])
        ceiling = scaled(50_000, c["exit"], c["rent"])
        assert result["fee_relief"] * 100_000 == cheaper - ceiling, index
        assert result["bridge_relief"] * 100_000 == without_bridge - current, index
        assert result["no_bridge_margin"] * 100_000 == without_bridge, index
        assert result["no_fee_margin"] * 100_000 == scaled(0, 0, c["rent"]), index
        assert result["no_setup_margin"] * 100_000 == scaled(c["entry"], c["exit"], 0), index
        controls = result["no_fee_margin"] + result["no_setup_margin"]
        assert controls * 100_000 == current + scaled(0, 0, 0), index
    return len(cases)
