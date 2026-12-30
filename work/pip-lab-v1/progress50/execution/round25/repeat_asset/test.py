from pathlib import Path
from runpy import run_path


rule = run_path(str(Path(__file__).with_name("rule.py")))
check = rule["check"]
U, W, P = rule["USDC"], rule["WSOL"], rule["PUMP"]
T, A, B, C = (n * 44 for n in "2345")


def step(src, dst, debit, credit, label=P, pool=A, bps=10000):
    return dict(input_mint=src, output_mint=dst, input_raw=debit,
                output_raw=credit, label=label, pool=pool, bps=bps)


def fixture(quote=W, split=True):
    buy = [step(quote, T, 120 if quote == W else 100, 90)]
    sale = [step(T, quote, 90, 110 if quote == W else 96)]
    if quote == W:
        if split:
            buy[:0] = [step(U, W, 40, 48, "Raydium", B, 4000),
                       step(U, W, 60, 72, "Raydium CP", C, 6000)]
            sale.extend([step(W, U, 55, 47, "Raydium CLMM", B, 5000),
                         step(W, U, 55, 49, "Raydium", C, 5000)])
        else:
            buy.insert(0, step(U, W, 100, 120, "Raydium", B))
            sale.append(step(W, U, 110, 96, "Raydium CP", B))
    return dict(mint=T, pool=A, quote_mint=quote,
                buy=dict(input_mint=U, output_mint=T, input_raw=100, output_raw=90, steps=buy),
                sale=dict(input_mint=T, output_mint=U, input_raw=90, output_raw=96, steps=sale))


passed = blocked = 0


def test(x, ok=False):
    global passed, blocked
    result = check(x)
    assert type(result) is tuple and all(type(code) is str and code for code in result)
    assert (result == ()) == ok, (x, result)
    passed += ok
    blocked += not ok


test(fixture(U), True)
test(fixture(W, False), True)
test(fixture(), True)
for parts in ((2000,) * 5, (2000,) * 4 + (1000, 1000)):
    x = fixture()
    x["buy"]["steps"][:-1] = [step(U, W, bps // 100, bps * 120 // 10000,
                                   "Raydium", str(i + 4) * 44, bps)
                               for i, bps in enumerate(parts)]
    test(x, len(parts) == 5)
for shift in (-2, -1, 1, 2):
    x = fixture()
    x["buy"]["steps"][0]["input_raw"] += shift
    x["buy"]["steps"][1]["input_raw"] -= shift
    test(x, abs(shift) == 1)
for k, v in (("mint", U), ("mint", W), ("mint", A), ("pool", T), ("pool", "0" * 44),
             ("mint", "2" * 42), ("quote_mint", U), ("quote_mint", []), ("buy", None),
             ("sale", None)):
    x = fixture()
    x[k] = v
    test(x)
for direction, target, bridge in (("buy", -1, 0), ("sale", 0, -1)):
    for k, v in (("input_mint", W), ("output_mint", W), ("steps", []),
                 ("steps", None), ("input_raw", True), ("output_raw", 2**64),
                 ("input_raw", 99), ("output_raw", 97)):
        x = fixture()
        x[direction][k] = v
        test(x)
    for i, k, v in ((target, "pool", B), (target, "label", "Raydium"),
                    (target, "input_mint", U), (target, "output_mint", U),
                    (target, "bps", 9999), (bridge, "bps", True),
                    (bridge, "bps", 4001), (bridge, "output_raw", 50),
                    (bridge, "input_raw", 0), (bridge, "pool", A), (bridge, "pool", W),
                    (bridge, "label", P), (bridge, "input_mint", C),
                    (bridge, "output_mint", T), (bridge, "input_raw", 1.0)):
        x = fixture()
        x[direction]["steps"][i][k] = v
        test(x)
    x = fixture()
    x[direction]["steps"].reverse()
    test(x)
    x = fixture(U)
    half = x[direction]["steps"][0]
    half["input_raw"] //= 2
    half["output_raw"] //= 2
    half["bps"] = 5000
    x[direction]["steps"].append(dict(half))
    test(x)
    for key in fixture()[direction]["steps"][0]:
        x = fixture()
        del x[direction]["steps"][0][key]
        test(x)
test(None)
print(f"{passed} valid cases accepted, {blocked} invalid cases withheld")
