"""Only invented observations. Integer UTC hours, audited fees in millionths."""
from decimal import Decimal as D


def check(evaluate):
    a, b = "BTC", "SOL"
    n = 0

    def expect(condition):
        nonlocal n
        if not condition:
            raise AssertionError(n + 1)
        n += 1

    def refused(*dates):
        return {(d, s, fee): {"status": "close"} for d, s in dates for fee in (0, 200)}

    def sale(d=0, s=a, times=(1, 1), nets=("1", "0.9")):
        return {(d, s, fee): {"status": "ok", "exit": t, "net": D(v)}
                for fee, t, v in zip((0, 200), times, nets, strict=True)}

    def broken(reviews, data):
        try:
            evaluate(reviews, data, 100)
        except ValueError:
            return True
        return False

    empty = evaluate([(0, "")], {}, 100)
    expect(empty == ({0: ""}, []))
    clock = [(0, a), (6, a), (12, a), (18, a), (24, a), (30, a)]
    first = sale(times=(1, 6))
    second = sale(12, a, (19, 24), ("-1", "-0.2"))
    data = first | second | refused((30, a))
    choices, log = evaluate(clock, data, 100)
    expect([r[6] for r in log] == ["paired", "busy", "paired", "busy", "busy", "refused"])
    expect([r[2] for r in log] == [0, 0, 1, 1, 1, 2])
    expect([r[5] for r in log] == [0, 0, 1, 1, 1, 0])
    expect(choices == {0: "", 6: "", 12: a, 18: a, 24: a, 30: ""})
    expect(log[-1][3:5] == (D(0), D("0.7")))
    # Pending returns change. Neither decisions nor observations through their sale hour move.
    altered = data | sale(12, a, (19, 24), ("500", "400"))
    c2, l2 = evaluate(clock, altered, 100)
    expect(log[:-1] == l2[:-1] and c2[30] == a)
    expect(evaluate(clock[:-1], data, 100)[1] == log[:-1])
    expect(evaluate(clock[2:], data, 100)[1][0][2:6] == (0, D(0), D(0), 0))
    for gains in (("1", "0"), ("1", "-0.1"), ("-1", "2")):
        offers = sale(nets=gains) | refused((6, a))
        expect(evaluate(clock[:2], offers, 100)[0][6] == "")
    for fee in (0, 200):
        for reason in ("close", "open"):
            pair = sale() | sale(6, a, (7, 7))
            pair[0, a, fee] = {"status": reason}
            r = evaluate(clock[:2], pair, 100)[1]
            expect(r[0][-1] == "refused" and r[1][-1] == "paired" and r[1][2] == 0)
    # Independent per-asset clocks overlap. A pending pair can still yield a retained nominee.
    r = evaluate([(0, a), (6, b), (12, b), (18, a)],
                 sale(times=(25, 25)) | sale(6, b, (7, 8)) | refused((12, b)), 100)[1]
    expect([x[2] for x in r] == [0, 0, 1, 0] and r[-1][-1] == "busy")
    # Keep original chronology across cutoff. A suppressed pick at hour 12 never reappears.
    r = evaluate([(d, a) for d in (0, 12, 684, 690, 696)],
                 sale(times=(16, 18)) | refused((684, a), (690, a), (696, a)), 750)[1]
    expect([x[2] for x in r] == [0, 0, 1, 1, 0] and r[1][-1] == "busy")
    expect(evaluate([(0, a)], {}, 25)[1][0][-1] == "late")
    expect(evaluate([(0, a)], sale(), 26)[1][0][-1] == "paired")
    expect(evaluate(clock[:2], sale(times=(6, 6)), 30)[1][-1][-1] == "busy")
    for missing in ({}, {(0, a, 0): {"status": "close"}}, sale(times=(0, 1)), sale(times=(1, 26))):
        expect(broken([(0, a)], missing))
    expect(broken([(0, a), (0, a)], sale()))
    expect(broken([(0, a), (6, a)], sale(nets=("NaN", "1")) | refused((6, a))))
    return n
