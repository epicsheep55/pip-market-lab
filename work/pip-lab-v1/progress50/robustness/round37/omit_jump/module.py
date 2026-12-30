"""Single-purchase omissions for raw moves on the same recorded units."""
from decimal import Decimal as D, InvalidOperation, localcontext


HOURS = (1, 4, 12, 24)


def _number(value):
    try:
        n = D(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid or missing input") from exc
    if not n.is_finite():
        raise ValueError("Nonfinite input")
    return n


def _text(n):
    return format(n, "f") if n else "0"


def _prepare(key, rows):
    window, feed, micro = key
    expected = dict(window=window, signal=feed, execution=feed, micro=micro, mode="daily")
    seen, prepared = set(), []
    for r in rows:
        d, symbol = r.get("decision"), r.get("symbol")
        if not d or d in seen or not symbol or any(r.get(k, v) != v for k, v in expected.items()):
            raise ValueError("Missing, duplicate or mismatched decision")
        seen.add(d)
        units, c2, c1, o0, c0, o1 = (_number(r.get(k)) for k in ("units", "c2", "c1", "o0", "c0", "o1"))
        if min(units, c2, c1, o0, c0, o1) <= 0:
            raise ValueError("Nonpositive quantity or price")
        marks = r.get("marks")
        if not isinstance(marks, dict) or set(marks) != set(HOURS):
            raise ValueError("Incomplete horizons")
        holding = {}
        for h, mark in marks.items():
            expected_mark = dict(feed=feed, micro=micro, decision=d, symbol=symbol, horizon=str(h))
            if not isinstance(mark, dict) or any(mark.get(k, v) != v for k, v in expected_mark.items()):
                raise ValueError("Mismatched mark")
            raw, gross = _number(mark.get("raw_exit")), _number(mark.get("gross"))
            if raw <= 0 or _number(mark.get("units", units)) != units or units * (raw - o1) != gross:
                raise ValueError("Gross move or quantity mismatch")
            holding[h] = gross
        prepared.append((d, symbol, units * (o1 - c1), units * (c1 - c2), holding))
    return sorted(prepared)


def _check(rows, h):
    n = len(rows)
    delay = sum((v[2] for v in rows), D(0))
    prior = sum((v[3] for v in rows), D(0))
    held = sum((v[4][h] for v in rows), D(0))
    original = delay > max(0, held)
    original_prior = delay > max(0, prior)
    passes = prior_passes = joint = 0
    weakest = weakest_prior = None
    for decision, symbol, own_delay, own_prior, own_held in rows:
        remaining = delay - own_delay
        margin = remaining - max(0, held - own_held[h])
        comparison = remaining - max(0, prior - own_prior)
        passes += margin > 0
        prior_passes += comparison > 0
        joint += margin > 0 and comparison > 0
        if weakest is None or margin < weakest[0]:
            weakest = margin, decision, symbol
        if weakest_prior is None or comparison < weakest_prior[0]:
            weakest_prior = comparison, decision, symbol

    def detail(x):
        return None if x is None else dict(margin=_text(x[0]), decision=x[1], symbol=x[2])

    return dict(n=n, passes=passes, prior_passes=prior_passes, joint_passes=joint,
                original=original, original_prior=original_prior,
                robust=n >= 2 and passes == n, prior_robust=n >= 2 and prior_passes == n,
                joint_robust=n >= 2 and joint == n,
                stable=n >= 2 and passes == (n if original else 0),
                prior_stable=n >= 2 and prior_passes == (n if original_prior else 0),
                weakest=detail(weakest), weakest_prior=detail(weakest_prior))


def analyze(cases):
    output = {}
    with localcontext() as ctx:
        ctx.prec = 50
        for key, rows in sorted(cases.items()):
            values = _prepare(key, rows)
            groups = {"all": values, "zec": [r for r in values if r[1] == "ZEC"],
                      "other": [r for r in values if r[1] != "ZEC"]}
            output["|".join(key)] = {
                group: {str(h): _check(cohort, h) for h in HOURS}
                for group, cohort in groups.items()
            }
    return output
