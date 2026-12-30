"""Synthetic boundary checks. Run with python -B -I -S test.py."""
from pathlib import Path
from runpy import run_path

check = run_path(str(Path(__file__).with_name("rule.py")))["check"]
assert __debug__
good = {"output_raw": 10001, "minimum_raw": 9926, "slippage_bps": 75,
        "impact_pct": "-0.01"}
pair = dict(profile="rehearsal75", buy=good, sale=good)
n = 0


def expect(x, *errors):
    global n
    assert check(x) == errors, (x, errors, check(x))
    n += 1


expect(pair)
expect(None, "quote_shape")
expect({}, "quote_profile")
for profile in ("screen", "75", None, 74, True, []):
    expect(dict(pair, profile=profile), "quote_profile")
expect(dict(pair, buy=None, sale=[]), "buy_quote_missing", "sale_quote_missing")
for side in ("buy", "sale"):
    def test(q, error=""):
        expect({**pair, side: q}, *((side + "_" + error,) if error else ()))

    for field, code in (("output_raw", "threshold"), ("minimum_raw", "threshold"),
                        ("slippage_bps", "slippage"), ("impact_pct", "impact")):
        test({k: v for k, v in good.items() if k != field}, code)
        for v in (None, True, 0, -1, 2**64, 75.0, "", [], {}):
            test({**good, field: v}, code)
    for v in (74, 76, "75", 100):
        test(dict(good, slippage_bps=v), "slippage")
    for v in ("0", "-0", "0.01", "-0.01", "00.001", "0.01" + "0" * 32):
        test(dict(good, impact_pct=v))
    for v in ("-0.010001", "0.010001", "0.01" + "0" * 31 + "1", "0" * 37,
              "0.01\n", "1e-3", " 0", "+0.01", "٠", ".01", "0.", "NaN", 0.01):
        test(dict(good, impact_pct=v), "impact")
    # Independent formula across a full 10,000-unit cycle and the uint64 edge.
    for out in (*range(1, 10001), 2**64 - 1, 2**64):
        floor_loss = out * 75 // 10000
        for delta in (-1, 0, 1):
            q = dict(good, output_raw=out, minimum_raw=out - floor_loss + delta)
            test(q, "threshold" if delta or out >= 2**64 else "")
    test(dict(good, output_raw=True, minimum_raw=1), "threshold")
    test(dict(good, output_raw=1, minimum_raw=True), "threshold")
    test(dict(good, output_raw=10001.0), "threshold")
    test(dict(good, minimum_raw=9926.0), "threshold")

    def screen(q, error=""):
        expect({**pair, "profile": "screen74", side: q}, *((side + "_" + error,) if error else ()))

    for v in (0, -1, 1.0, -0.75, "1e-2", "-1.0E-002", "0" * 40):
        screen(dict(good, impact_pct=v))
    for v in (True, False, None, 1.0000000000000002, -1.1, float("nan"), float("inf"),
              "0" * 41, "1e-0002", "1.000000000000000000000000000001e-2", "1", "0.02"):
        screen(dict(good, impact_pct=v), "impact")
    for v in (True, 74.0, -1, 76, "74", None):
        screen(dict(good, slippage_bps=v), "slippage")
    # At 10,001 units and 74 bps both rounded amounts clear the worst-case cap.
    for minimum in (9926, 9927):
        screen(dict(good, slippage_bps=74, minimum_raw=minimum))
    # At 1,000 units the floor 992 would lose 80 bps. Only 993 is allowed.
    screen(dict(good, output_raw=1000, slippage_bps=74, minimum_raw=992), "threshold")
    screen(dict(good, output_raw=1000, slippage_bps=74, minimum_raw=993))
    for bps in range(76):
        for out in (1, 133, 134, 999, 1000, 9999, 10000, 10001, 2**64 - 1):
            floor, remainder = divmod(out * (10000 - bps), 10000)
            legal = {floor, floor + bool(remainder)}
            for minimum in range(floor - 1, floor + 3):
                ok = minimum in legal and out - minimum <= out * 75 // 10000
                screen(dict(good, slippage_bps=bps, output_raw=out, minimum_raw=minimum),
                       "" if ok else "threshold")
print(f"{n}/{n} synthetic checks passed")
