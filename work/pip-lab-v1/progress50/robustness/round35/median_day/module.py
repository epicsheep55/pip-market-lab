"""Fixed-cohort changes between preselected hours. No price access."""
from decimal import Context, Decimal as D, localcontext


INTERVALS = ((1, 4), (4, 12), (12, 24), (1, 24), (4, 24))
HOURS = (1, 4, 12, 24)


def _read(row):
    debit = D(row["debit"])
    marks = {}
    stopped = None
    for hour in HOURS:
        mark = row["marks"][hour]
        net, gross, credit = (D(mark[k]) for k in ("net", "gross", "credit"))
        if (not all(v.is_finite() for v in (debit, net, gross, credit))
                or credit - debit != net or gross < net):
            raise ValueError("unreconciled mark")
        if mark["reason"] not in ("stop", "time"):
            raise ValueError("unknown sale reason")
        state = (mark["exit"], mark["reason"], D(mark["sell"]), net, gross, credit)
        if stopped is not None and state != stopped:
            raise ValueError("prior stop changed at a later horizon")
        if mark["reason"] == "stop":
            stopped = state
        marks[hour] = net, gross
    return marks


def _changes(cohort, start, end):
    improving = fading = tied = lost = recovered = stayed_up = stayed_down = 0
    before = after = raw_change = cost_change = D(0)
    for marks in cohort:
        a, ag = marks[start]
        b, bg = marks[end]
        before += a
        after += b
        raw_change += bg - ag
        cost_change += (bg - b) - (ag - a)
        improving += b > a
        fading += b < a
        tied += b == a
        lost += a > 0 >= b
        recovered += a <= 0 < b
        stayed_up += min(a, b) > 0
        stayed_down += max(a, b) <= 0
    if not (after - before == raw_change - cost_change and
            len(cohort) == improving + fading + tied == lost + recovered + stayed_up + stayed_down):
        raise ValueError("paired change totals failed to reconcile")
    return dict(count=len(cohort), improving=improving, fading=fading, tied=tied,
                positive_to_nonpositive=lost, recoveries=recovered,
                stayed_positive=stayed_up, stayed_nonpositive=stayed_down,
                start_net=format(before, "f"), end_net=format(after, "f"),
                delta=format(after - before, "f"), gross_delta=format(raw_change, "f"),
                cost_delta=format(cost_change, "f"))


def analyze(cases):
    results = {}
    with localcontext(Context(prec=64)):
        for case, rows in sorted(cases.items()):
            groups = {"all": [], "zec": [], "other": []}
            seen = set()
            for row in rows:
                if row["decision"] in seen or not row["symbol"]:
                    raise ValueError("duplicate decision or absent coin")
                seen.add(row["decision"])
                marks = _read(row)
                groups["all"].append(marks)
                groups["zec" if row["symbol"] == "ZEC" else "other"].append(marks)
            results["|".join(case)] = {
                f"{a}-{b}": {k: _changes(cohort, a, b) for k, cohort in groups.items()}
                for a, b in INTERVALS
            }
    return results
