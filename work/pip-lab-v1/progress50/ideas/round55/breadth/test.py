"""PIP-409 synthetic cases only. Six-bit strings retain leading zeroes."""
from decimal import Decimal as D, localcontext


def test(gate):
    evaluate, names = gate["evaluate"], gate["SYMS"]
    tested = 0

    def check(condition):
        nonlocal tested
        if not condition:
            raise AssertionError(tested + 1)
        tested += 1

    def levels(series):
        # Perturb every nonendpoint. Equal observations at the endpoints must still tie.
        path = [D(1 + (i * 73) % 151) for i in range(168)]
        path[-25::4] = list(map(D, series))
        return tuple(path)

    def pattern(bits):
        values = [1]
        for bit in bits:
            values.append(values[-1] * (3 if bit == "1" else 2))
        return levels(values)

    base = dict.fromkeys(names, pattern("000000"))
    for s in names:
        for mask in range(64):
            bits = format(mask, "06b")
            result = evaluate({**base, s: pattern(bits)})
            check(result["rising"] == 7 and result[s] == bits)
            check(result["maximum"] == bits.count("1") and result["ties"] == (1 if mask else 7))
            check(result["winner"] == (s if mask else "") and
                  all(result[x] == "000000" for x in names if x != s))
    equal = evaluate({**base, "SOL": pattern("101010"), "BTC": pattern("010101")})
    check((equal["maximum"], equal["ties"], equal["winner"]) == (3, 2, ""))
    # Peer middle ratios 0.9 and 1.1. Equality must not win on zero return.
    medians = {s: levels([100]*6 + [end]) for s, end in zip(names, [80,85,90,100,110,115,120])}
    check(evaluate(medians)["SOL"] == "000000")
    medians["SOL"] = levels([100]*6 + ["100.0000000000000000000000000000000001"])
    with localcontext() as ctx:
        ctx.prec = 2
        check(evaluate(medians)["SOL"] == "000001")
    # One leader declines less than peers five times, then falls behind the daily rally.
    winner = levels([100,99,98,97,96,95,94])
    laggard = levels([100,90,80,70,60,50,40])
    recovering = levels([100,90,80,70,60,50,101])
    for n in range(7):
        fixture = {s: recovering if i < n else laggard for i, s in enumerate(names)}
        fixture["ZEC"] = winner
        row = evaluate(fixture)
        check(row["rising"] == n and row["winner"] == ("ZEC" if n >= 4 else ""))
        check(row["ZEC"][:5] == "11111")
    for exp in (-500000, 500000):
        exact = levels([f"{2**i}E{exp}" for i in range(7)])
        check(evaluate({**base, "SOL": exact})["maximum"] == 0)
    bad = [{}, {**base, "other": winner}, {**base, "ETH": winner[:-1]}, {**base, "SOL": (*winner,D(5))}]
    for value in (D(0), D(-1), D("NaN"), D("Infinity"), 1.0):
        bad.append({**base, "BTC": (value, *winner[1:])})
    for invalid in bad:
        try:
            evaluate(invalid)
        except ValueError:
            check(True)
        else:
            raise AssertionError("Malformed history accepted")
    return tested
