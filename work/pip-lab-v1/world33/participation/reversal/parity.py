"""Independent fictional 12-month controls. No imports from the calculator.

For each calendar month, count eligible sales months whose cash dates have
arrived before default. Cap their cumulative gross once and charge collection
on that cumulative amount. All monetary comparisons are exact.
"""

from fractions import Fraction as F


def _expected(case):
    group = F(case["sales"]) * F(case["pool"]) / 100
    individual = group * F(case["share"]) / 100
    face, cap = F(case["principal"]), F(case["cap"])
    outlay = face * (100 + F(case["entry"])) / 100
    retained = (100 - F(case["collect"])) / 100
    delay = int(case["delay"])
    last = 12 if case["stop"] == "none" else int(case["stop"]) - 1
    gross = [min(cap, individual * max(0, min(month, last) - delay))
             for month in range(1, 13)]
    series = [value * retained for value in gross]
    cash = series[-1]
    net = cash - outlay
    fields = dict(group=group, individual=individual, outlay=outlay,
                  gross=gross[-1], cash=cash, recovered=min(face, cash),
                  profit=max(0, net), gap=max(0, -net), net=net,
                  fee=gross[-1] - cash, capLeft=cap - gross[-1])
    return {
        **{key: str(amount) for key, amount in fields.items()},
        "breakEven": next((m for m, value in enumerate(series, 1) if value >= outlay), None),
        "series": [str(value) for value in series],
    }


def check_vectors() -> list[dict]:
    """Plain JSON-compatible cases with all money expressed as exact strings."""
    base = dict(sales="300", pool="10", share="20", principal="50", entry="1",
                collect="2", cap="65", delay="2", stop="none")
    changes = (
        {},                                      # Reference case.
        dict(stop="11"), dict(stop="12"),        # Default around break-even.
        dict(stop="1"), dict(delay="12"),        # No receipts for different reasons.
        dict(delay="11"), dict(sales="0"),
        dict(sales="450", cap="50", stop="9"),   # 5 x 9 plus a clipped 5.
        dict(sales="450", cap="50", stop="8"),   # No clipped final payment.
        dict(sales="250", cap="50", entry="0", collect="0"),  # Month 12 tie.
        dict(sales="333.33", pool="7.25", share="16.67", principal="30.05",
             entry="0.75", collect="1.25", cap="37.61", delay="1", stop="11"),
        dict(pool="100", share="100", cap="50", delay="0", stop="2"),
    )
    vectors = []
    for change in changes:
        case = base | change
        vectors.append({"input": case, "expected": _expected(case)})

    # Fixed independent landmarks, including the two clipping outcomes.
    rows = [v["expected"] for v in vectors]
    assert [r["breakEven"] for r in rows[:3]] == [11, None, 11]
    assert [F(r["cash"]) for r in rows[:3]] == [F("58.8"), F("47.04"), F("52.92")]
    assert rows[3]["series"] == rows[4]["series"] == rows[6]["series"] == ["0"] * 12
    assert F(rows[5]["cash"]) == F("5.88")
    assert rows[7]["cash"] == "49" and F(rows[7]["gap"]) == F("1.50")
    assert F(rows[8]["cash"]) == F("44.10") and rows[8]["capLeft"] == "5"
    assert rows[9]["breakEven"] == 12 and rows[9]["net"] == "0"
    return vectors
