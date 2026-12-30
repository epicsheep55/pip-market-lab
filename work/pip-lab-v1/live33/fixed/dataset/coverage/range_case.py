"""Price-band information lost on rounding. Synthetic math only, no app imports."""

import ast
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "operator/trial02"
PINS = {
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "live/routes.py": "28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
    "live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
}


def require(test, why):
    if not test:
        raise ValueError(why)


def source_math():
    trees = []
    for path, pin in PINS.items():
        data = (ROOT / path).read_bytes()
        require(sha256(data).hexdigest() == pin, "source drift")
        trees.append(ast.parse(data))
    preview, routes, admission = trees
    measure, = [f for f in preview.body if getattr(f, "name", "") == "measure"]
    slip, = [n for n in preview.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "SLIP"]
    require(ast.literal_eval(slip.value) == 75, "slippage")
    call, = [n for n in ast.walk(measure) if isinstance(n, ast.Call)
             and ast.unparse(n.func) == "validate_route_price"]
    require([ast.unparse(v) for v in call.args[2:4]] == ["decoded.minimum", "decoded.out_amount"],
            "preview no longer uses both quantities")
    # Isolate the expression for the ceiling and the final two-sided predicate.
    decoder, = [n for n in ast.walk(routes) if isinstance(n, ast.Compare) and n.lineno == 365]
    validator, = [n for n in ast.walk(admission) if isinstance(n, ast.Call) and n.lineno == 337
                  and ast.unparse(n.func) == "require"]
    return (compile(ast.Expression(decoder.comparators[0]), "<ceiling>", "eval"),
            compile(ast.Expression(validator.args[0]), "<band>", "eval"))


def check():
    ceiling, band = source_math()
    # Both token and settlement have six decimals. One settlement unit is
    # marked at 1 and the token at 3/2. The inequalities are exact products.
    def leg(buy, raw, out):
        minimum = eval(ceiling, {"__builtins__": {}, "out": out, "slippage_bps": 75})
        require(minimum == -(-(out * 397) // 400), "independent rounding")
        expected = Fraction(raw) * (Fraction(2, 3) if buy else Fraction(3, 2))
        lower, upper = expected * Fraction(97, 100), expected * Fraction(103, 100)
        spot, scale = Decimal("1.5"), Decimal(10) ** 6
        num, den = (raw * scale, scale * spot) if buy else (raw * spot * scale, scale)
        with localcontext(prec=96):
            passed = eval(band, {"__builtins__": {}, "D": Decimal, "quoted": out, "minimum": minimum,
                                 "numerator": num, "denominator": den})
        require(passed == (lower <= minimum <= out <= upper), "independent price band")
        return minimum, passed, lower, upper

    records = {}
    for side, options in (("entry", [(343333, 500000), (343334, 500000)]),
                          ("exit", [(333460, 511333), (333460, 511334)])):
        paths = []
        for forward, reverse in options:
            a = leg(True, 500000, forward)
            # The second leg is a counterfactual arithmetic check only.
            # A reader must stop before exit if the entry has already failed.
            b = leg(False, a[0], reverse)
            paths.append((a, b))
        index = int(side == "exit")
        inside, outside = (p[index] for p in paths)
        require([p[0][0] for p in paths] == [paths[0][0][0]] * 2 and
                [p[1][0] for p in paths] == [paths[0][1][0]] * 2, "different retained minima")
        require(inside[1] and not outside[1] and all(p[1-index][1] for p in paths), "collision")
        records[side] = {"outputs": [p[index] for p in options], "common_minimum": inside[0],
                         "lower_exact": str(inside[2]), "upper_exact": str(inside[3]),
                         "band_passes": [inside[1], outside[1]]}
    return {"fictional": True, "fixed_input": 500000, "token_decimals": 6, "slippage_bps": 75,
            "band_percent": 3, "ambiguous_legs": len(records), "examples": records,
            "requests": 0, "pair_credit": 0}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
