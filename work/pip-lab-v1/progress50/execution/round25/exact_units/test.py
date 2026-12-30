"""Synthetic malformed-value and boundary checks, isolated from other validators."""
from pathlib import Path
from runpy import run_path
from decimal import Decimal

check = run_path(str(Path(__file__).with_name("rule.py")))["check"]
limit = (1 << 64) - 1
count = 0


def test(data, ok=False, code=None):
    global count
    result = check(data)
    assert type(result) is tuple and all(type(s) is str and 0 < len(s) < 64 for s in result)
    assert (result == ()) == ok, (result, data)
    assert code is None or code in result
    count += 1

usdc = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


def leg(a, b, m):
    return dict(mode="ExactIn", input_raw=a, output_raw=b, minimum_raw=m,
                steps=[dict(input_raw=a, output_raw=b)])


def fixture(out=1000, minimum=995, result=498000, floor=495000):
    buy, sale = leg(500000, out, minimum), leg(minimum, result, floor)
    buy["input_mint"] = sale["output_mint"] = usdc
    return dict(buy=buy, sale=sale)


test(fixture(), True)
for n in (1, limit):
    test(fixture(n, n, n, n), True)
for obj in (None, (), [], 1, "{}", {}):
    test(obj)
for name, endpoint in (("buy", "input_mint"), ("sale", "output_mint")):
    x = fixture()
    x[name] = None
    test(x)
    for key, bad in (("mode", "ExactOut"), ("mode", None), (endpoint, "USDC"),
                     ("steps", []), ("steps", [None]), ("steps", 1)):
        x = fixture()
        x[name][key] = bad
        test(x)
    x = fixture()
    x[name]["minimum_raw"] = x[name]["output_raw"] + 1
    test(x, code="amount_minimum")
    for nested in (False, True):
        fields = ("input_raw", "output_raw") + (() if nested else ("minimum_raw",))
        for key in fields:
            x = fixture()
            part = x[name]["steps"][0] if nested else x[name]
            n = part.pop(key)
            test(x)
            for bad in (True, False, None, 0, -1, limit + 1, str(n), float(n), n + .5, Decimal(n), [], {}, float("nan")):
                part[key] = bad
                test(x, code="amount_step_range" if nested else "amount_range")
for name, values, code in (("buy", (499999, 500001), "amount_principal"),
                            ("sale", (994, 996, 1000), "amount_reverse")):
    for n in values:
        x = fixture()
        x[name]["input_raw"] = x[name]["steps"][0]["input_raw"] = n
        test(x, code=code)
print(count, "synthetic quantity checks passed")
