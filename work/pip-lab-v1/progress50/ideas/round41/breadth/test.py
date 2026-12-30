"""Only synthetic prices. Test both 24-hour boundaries and the exact minimum."""
from decimal import Decimal as D, localcontext


def test(gate):
    evaluate, names = gate["evaluate"], gate["SYMS"]
    total = 0

    def check(condition):
        nonlocal total
        if not condition:
            raise AssertionError(total + 1)
        total += 1

    def path(*levels):
        return (D(100),) * (168 - len(levels)) + tuple(map(D, levels))

    def expected(risers, n, d, ties, symbol):
        return dict(risers=risers, minimum_numerator=n, minimum_denominator=d, ties=ties, symbol=symbol)

    up, down, flat = path(110), path(90), path(100)
    check(evaluate(dict.fromkeys(names, flat)) == expected(0, 0, 1, 7, ""))
    check(evaluate(dict.fromkeys(names, up)) == expected(7, 1, 100, 7, ""))
    for i, name in enumerate(names):
        peers = [s for s in names if s != name]
        for j in range(7):
            sample = {s: up if k < j else down for k, s in enumerate(peers)}
            target = name if j >= 4 else ""
            check(evaluate({**sample, name: flat}) == expected(j, 0, 1, 1, target))
            check(evaluate({**sample, name: path(99)}) == expected(j, 1, 10000, 1, target))
            check(evaluate({**sample, name: path(101)}) ==
                  expected(j + 1, 1, 10000, 1, name if j >= 3 else ""))
    sample = dict.fromkeys(names, up)
    # Gross ratios 101/100 and 100/101. The squared sum is 1/10000 + 1/10201.
    sample["SOL"] = path(101, 100)
    check(evaluate(sample) == expected(6, 20201, 102010000, 1, "SOL"))
    sample["BTC"] = path(*([100] * 1 + [101] * 23 + [100]))
    check(evaluate(sample) == expected(5, 20201, 102010000, 2, ""))
    # 24 equal simple returns of 1/100, expressed as exact integer closes.
    sequence = tuple(D(101 ** k * 100 ** (24-k)) for k in range(25))
    sample = {**dict.fromkeys(names, up), "BNB": path(*sequence)}
    sample["BNB"] = (*sample["BNB"][:-26], D(1), *sample["BNB"][-25:])
    with localcontext() as ctx:
        ctx.prec = 2
        check(evaluate(sample) == expected(7, 3, 1250, 1, "BNB"))
    # A difference smaller than binary floating-point precision cannot become a tie.
    sample = {**dict.fromkeys(names, up), "ETH": path("101.00000000000000000000000001"), "BTC": path(101)}
    check(evaluate(sample) == expected(7, 1, 10000, 1, "BTC"))
    for exp in (-500000, -20, 0, 25, 500000):
        scaled = [D(f"100E{exp}")] * 167 + [D(f"101E{exp}")]
        check(evaluate({**sample, "ETH": scaled}) == expected(7, 1, 10000, 2, ""))
    bad = [{}, {**sample, "other": up}, {**sample, "SOL": up[1:]}, {**sample, "SOL": (*up, D(1))}]
    for x in (D(0), D(-1), D("Infinity"), D("NaN"), 1.0):
        bad.append({**sample, "SOL": (x, *up[1:])})
    for malformed in bad:
        try:
            evaluate(malformed)
        except ValueError:
            check(True)
        else:
            raise AssertionError("Invalid prior history accepted")
    return total
