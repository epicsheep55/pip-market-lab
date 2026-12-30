"""Equal weight per historical case. Keep zeros and never pool sale counts."""
from fractions import Fraction
from itertools import product


GROUPS = tuple(product(("full", "restart"), ("whole", "dropped"), (0, 200)))
RATES = ("cents", "uplift_pct", "fee_pct", "hurdle_pct")


def _median(ordered):
    n = len(ordered)
    if not n:
        return None
    return (ordered[(n - 1) // 2] + ordered[n // 2]) / 2


def _validate(row):
    sales, gap = row["sales"], row["needed"]
    if type(sales) is not int or sales < 0 or type(row["exceeds"]) is not bool:
        raise ValueError("Invalid sale count or expense flag")
    if type(gap) is not Fraction or gap < 0:
        raise ValueError("Nonnegative exact recovery required")
    if row["exceeds"] and not gap:
        raise ValueError("Cannot exceed expenses without a positive gap")
    if sales == 0:
        if gap or any(row[name] is not None for name in RATES):
            raise ValueError("Empty ledger requires zero gap and undefined rates")
        return
    for name in RATES:
        value = row[name]
        if type(value) is not Fraction or value < 0:
            raise ValueError("Required exact rate missing or invalid")


def summarize(rows):
    """Return eight records. Each denominator counts cases, including zero gaps."""
    groups = {key: {} for key in GROUPS}
    for row in rows:
        key = row["window"], row["scope"], row["micro"]
        case = row["rule"], row["feed"]
        if type(row["micro"]) is not int or key not in groups or case in groups[key]:
            raise ValueError("Unknown group or duplicate case")
        _validate(row)
        groups[key][case] = row
    roster = groups[GROUPS[0]].keys()
    output = []
    for (window, scope, micro), cases in groups.items():
        if not roster or cases.keys() != roster:
            raise ValueError("Unmatched rule and feed coverage")
        records = list(cases.values())
        result = dict(window=window, scope=scope, micro=micro, cases=len(records),
                      defined=sum(r["sales"] > 0 for r in records),
                      positive_gap=sum(r["needed"] > 0 for r in records),
                      exceeds=sum(r["exceeds"] for r in records))
        for name in RATES:
            values = sorted(r[name] for r in records if r[name] is not None)
            result[name + "_median"] = _median(values)
            if name in ("cents", "uplift_pct"):
                result[name + "_min"] = values[0] if values else None
                result[name + "_max"] = values[-1] if values else None
        output.append(result)
    return output


def tests():
    """Synthetic matched panels, excluding undefined rates but counting every case."""
    f = Fraction
    groups = []
    for index, (window, scope, micro) in enumerate(GROUPS):
        base = dict(window=window, scope=scope, micro=micro, feed="synthetic")
        groups.append([
            dict(base, rule="a", sales=900, needed=f(0), exceeds=False,
                 cents=f(0), uplift_pct=f(0), fee_pct=f(1, 5), hurdle_pct=f(1, 3)),
            dict(base, rule="b", sales=1, needed=f(index+1, 300), exceeds=True,
                 cents=f(index+1, 3), uplift_pct=f(index+1, 2), fee_pct=f(1, 4), hurdle_pct=f(2, 5)),
            dict(base, rule="c", sales=0, needed=f(0), exceeds=False,
                 cents=None, uplift_pct=None, fee_pct=None, hurdle_pct=None),
            dict(base, rule="d", sales=2, needed=f(1, 100), exceeds=False,
                 cents=f(1, 2), uplift_pct=f(1), fee_pct=f(1, 3), hurdle_pct=f(1)),
        ])
    panel = [r for group in groups for r in group[:3]]
    before = [dict(r) for r in panel]
    result = summarize(panel[::-1])
    assert len(result) == 8 and panel == before
    for i, row in enumerate(result):
        assert (row["window"], row["scope"], row["micro"]) == GROUPS[i]
        assert (row["cases"], row["defined"], row["positive_gap"], row["exceeds"]) == (3, 2, 1, 1)
        assert (row["cents_min"], row["cents_median"], row["cents_max"]) == (0, f(i+1, 6), f(i+1, 3))
        assert (row["uplift_pct_min"], row["uplift_pct_median"], row["uplift_pct_max"]) == (
            0, f(i+1, 4), f(i+1, 2))
        assert row["fee_pct_median"] == f(9, 40) and row["hurdle_pct_median"] == f(11, 30)
    odd = summarize([r for group in groups for r in group])
    assert odd[0]["cents_median"] == f(1, 3) and odd[-1]["cents_median"] == f(1, 2)
    empty = summarize([g[2] for g in groups])
    assert all(r["cases"] == 1 and r["defined"] == 0 and
               all(r[k] is None for k in r if k.endswith(("_min", "_median", "_max")))
               for r in empty)
    bad = (
        panel[:-1], panel + [panel[0]],
        [dict(panel[0], cents=None)] + panel[1:],
        [dict(panel[0], micro=False)] + panel[1:],
        [dict(panel[0], fee_pct=0.2)] + panel[1:],
        [dict(panel[0], exceeds=True)] + panel[1:],
        [dict(panel[0], needed=f(-1))] + panel[1:],
        panel[:2] + [dict(panel[2], hurdle_pct=f(0))] + panel[3:],
    )
    for broken in bad:
        try:
            summarize(broken)
        except ValueError:
            continue
        raise AssertionError("Malformed or unmatched distribution accepted")
    return 3 + len(bad)
