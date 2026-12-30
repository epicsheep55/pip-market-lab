"""Matched preceding hour and delay for fixed purchases. No holding marks used."""
from decimal import Context, Decimal
from fractions import Fraction as F


def _number(x):
    return format(Context(prec=64).divide(Decimal(x.numerator), Decimal(x.denominator)), "f")


def _pair(row):
    q, c2, c1, o1 = (F(row[k]) for k in ("units", "c2", "c1", "o1"))
    if min(q, c2, c1, o1) <= 0:
        raise ValueError("nonpositive units or price")
    return q * (c1 - c2), q * (o1 - c1), (c1 - c2) / c2, (o1 - c1) / c1


def _summary(pairs):
    n = len(pairs)
    prior, delay, rp, rd = (sum((p[j] for p in pairs), F(0)) for j in range(4))
    def mean_pct(total):
        return _number(100 * total / n) if n else None

    result = dict(
        n=n, prior=_number(prior), delay=_number(delay), delta=_number(delay - prior),
        prior_pct=mean_pct(rp), delay_pct=mean_pct(rd), delta_pct_points=mean_pct(rd - rp),
        delay_dominates_dollars=(delay > max(0, prior)) if n else None,
        delay_dominates_pct=(rd > max(0, rp)) if n else None,
    )
    for i, name in enumerate(("prior", "delay")):
        result[name + "_positive"] = sum(p[i] > 0 for p in pairs)
        result[name + "_negative"] = sum(p[i] < 0 for p in pairs)
        result[name + "_flat"] = sum(p[i] == 0 for p in pairs)
    result.update(
        positive_to_nonpositive=sum(a > 0 >= b for a, b, _, _ in pairs),
        nonpositive_to_positive=sum(a <= 0 < b for a, b, _, _ in pairs),
        positive_to_negative=sum(a > 0 > b for a, b, _, _ in pairs),
        negative_to_positive=sum(a < 0 < b for a, b, _, _ in pairs),
        positive_delay_beats_prior=sum(b > max(0, a) for _, _, a, b in pairs),
        positive_prior_beats_delay=sum(a > max(0, b) for _, _, a, b in pairs),
        return_higher=sum(b > a for _, _, a, b in pairs),
        return_lower=sum(b < a for _, _, a, b in pairs),
        return_tied=sum(b == a for _, _, a, b in pairs),
        positive_delay_beats_prior_dollars=sum(b > max(0, a) for a, b, _, _ in pairs),
    )
    return result


def analyze(cases):
    results = {}
    for case, rows in sorted(cases.items()):
        groups = {"all": [], "zec": [], "other": []}
        seen = set()
        for row in rows:
            if row["decision"] in seen or not row["symbol"]:
                raise ValueError("duplicate decision or missing coin")
            seen.add(row["decision"])
            pair = _pair(row)
            groups["all"].append(pair)
            groups["zec" if row["symbol"] == "ZEC" else "other"].append(pair)
        results["|".join(case)] = {k: _summary(v) for k, v in groups.items()}
    return results
