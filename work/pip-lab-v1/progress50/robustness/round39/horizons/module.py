"""Contributions of existing restart purchases at independent holding marks."""
from decimal import Decimal as D
from fractions import Fraction

HOURS = (1, 4, 12, 24)
CASES = ("kucoin|0", "binance|0", "kucoin|200", "binance|200")


def positive(value):
    x = D(value)
    if not x.is_finite() or x <= 0:
        raise ValueError("Missing or invalid price or quantity")
    return x


def summarize(rows):
    n = len(rows)
    if not n:
        raise ValueError("Empty contribution group")
    waiting = D(0)
    waiting_return = Fraction()
    gross = {h: D(0) for h in HOURS}
    net = {h: D(0) for h in HOURS}
    raw = {h: Fraction() for h in HOURS}
    for row in rows:
        q, close, opening = (positive(row[k]) for k in ("units", "c1", "o1"))
        waiting += q * (opening - close)
        waiting_return += Fraction(opening) / Fraction(close) - 1
        if set(row["marks"]) != set(HOURS):
            raise ValueError("Missing or unexpected holding checkpoint")
        for h in HOURS:
            mark = row["marks"][h]
            if int(mark["horizon"]) != h or D(mark["units"]) != q or D(mark["debit"]) != D(row["debit"]):
                raise ValueError("Wrong frozen checkpoint or lot")
            level = positive(mark["raw_exit"])
            g, v = D(mark["gross"]), D(mark["net"])
            if g != q * (level - opening) or v != D(mark["credit"]) - D(row["debit"]):
                raise ValueError("Checkpoint does not reconcile with its purchase")
            if h == 24 and (g != D(row["gross"]) or v != D(row["net"])):
                raise ValueError("Final checkpoint disagrees with recorded sale")
            gross[h] += g
            net[h] += v
            raw[h] += Fraction(level) / Fraction(opening) - 1
    marks = {str(h): dict(gross=format(gross[h], "f"), net=format(net[h], "f"),
                         cost=format(gross[h] - net[h], "f"), raw_pct=float(100 * raw[h] / n))
             for h in HOURS}
    return dict(n=n, wait=format(waiting, "f"), wait_pct=float(100 * waiting_return / n), marks=marks)


def analyze(rows):
    cases = {case: [] for case in CASES}
    seen = set()
    for row in rows:
        feed = row["signal"]
        case = feed + "|" + row["micro"]
        key = case, row["decision"]
        if (case not in cases or row["execution"] != feed or row["window"] != "restart"
                or row["mode"] != "daily" or key in seen or row["pair"] not in ("shared", "unshared")):
            raise ValueError("Invalid or repeated restart purchase")
        seen.add(key)
        cases[case].append(row)
    report = {}
    for case, records in cases.items():
        shared = [r for r in records if r["pair"] == "shared"]
        unshared = [r for r in records if r["pair"] == "unshared"]
        if (len(records), len(shared), len(unshared)) != (35, 27, 8):
            raise ValueError("Incorrect restart cohort size")
        report[case] = dict(all=summarize(records), shared=summarize(shared), unshared=summarize(unshared))
    return report
