"""Independent necessary identities for PIP-82 aggregate tables."""
from collections import Counter


SETUPS = ("none", "target", "both")
HORIZONS = ("quarter", "later")
MODES = ("first", "repeat", "all")
AUDIT = set("incomplete_file_tail unreadable_line unlocated reference_or_other invalid_evidence "
            "invalid_lookback duplicate other_roster".split())
JOINS = set("tied_anchor anchor_history absent tied_later cycle later_history paired".split())
GAINS = set("p07 p2 p5 p10".split())
BANDS = GAINS | {"zero", "below", "small"}
LOTS = set("unavailable anchor_quote later_quote unordered scale more same partial".split())
INPUT = set("unpriced outside different cost ceiling return stop screen".split())
CASH = {"low", "over", "unavailable"}
TIMES = {"inside", "outside", "unavailable"}
QTY = ("same", "partial")


class InvalidAggregate(ValueError):
    """Contains only controlled validation messages."""


def check(test, code):
    if not test:
        raise InvalidAggregate(code)


def exact(obj, keys):
    check(type(obj) is dict and set(obj) == set(keys), "schema")


def integer(v):
    return type(v) is int and 0 <= v < 2**63


def counts(d, allowed, total=None):
    check(type(d) is dict and set(d) <= allowed, "unknown category")
    check(all(integer(x) and x > 0 for x in d.values()), "count outside sparse format")
    check(total is None or sum(d.values()) == total, "denominator")
    return Counter(d)


def combine(tables):
    """Reduce each column independently, using a maximum for endpoint reuse."""
    if not tables:
        return None
    def reduce_column(values, key):
        if all(integer(value) for value in values):
            return max(values) if key == "largest" else sum(values)
        check(all(type(value) is dict for value in values), "mixed types")
        return {k: reduce_column([v[k] for v in values if k in v], k)
                for k in sorted(set().union(*(v.keys() for v in values)))}
    return reduce_column(tables, "")


def case_check(case, n, pairs, qty, scales, rises):
    exact(case, ("input", "cash", "eligible", "exact", "gain", "lots", "matched_lots"))
    stage = counts(case["input"], INPUT, n)
    check(qty["anchor_quote"] <= stage["unpriced"] <= qty["anchor_quote"] + n - pairs, "anchor price")
    cash, eligible, known = [counts(case[k], CASH, n) for k in ("cash", "eligible", "exact")]
    gain = counts(case["gain"], {"none", "unmatched", "over", "low"}, n)
    comparable = sum(qty[k] for k in QTY)
    check(cash["unavailable"] == n-comparable, "priced quantity")
    check(gain["none"] == n-rises, "chart cross")
    check(n-eligible["unavailable"] <= stage["screen"], "entry filter")
    check(eligible["unavailable"] <= n-comparable + n-stage["screen"], "entry intersection")
    table = {}
    for field, roll in (("lots", cash), ("matched_lots", eligible)):
        c = counts(case[field], {q+"_"+v for q in LOTS for v in CASH}, n)
        for q in LOTS:
            check(sum(c[q+"_"+k] for k in CASH) == qty[q], "quantity margin")
            if q not in QTY:
                check(c[q+"_unavailable"] == qty[q], "unpriced or larger lot")
            elif field == "lots":
                check(c[q+"_unavailable"] == 0, "missing comparable lot")
        for k in CASH:
            check(sum(c[q+"_"+k] for q in LOTS) == roll[k], "cash margin")
        table[field] = c
    raw, matched = table["lots"], table["matched_lots"]
    priced_same = qty["same"] - matched["same_unavailable"]
    check(priced_same - scales["missing"] <= n-known["unavailable"] <= min(scales["both"], priced_same),
          "declared decimals")
    check(gain["unmatched"] <= known["unavailable"], "chart gap")
    for k in ("over", "low"):
        check(gain[k] <= known[k] <= matched["same_"+k], "exact comparison")
        for q in QTY:
            check(matched[q+"_"+k] <= raw[q+"_"+k], "matched subset")
    return stage, cash, eligible, known, gain, raw, matched


def group(g, n):
    exact(g, ("match", "chart", "quantity", "decimals", "chart_time", "sale_time", *SETUPS))
    match = counts(g["match"], JOINS, n)
    paired = match["paired"]
    chart = counts(g["chart"], BANDS | {"age", "invalid", "unordered", "unavailable"}, n)
    qty = counts(g["quantity"], LOTS, n)
    scales = counts(g["decimals"], {"both", "missing", "unavailable"}, n)
    check(chart["unavailable"] == qty["unavailable"] == n-paired, "paired totals")
    priced = sum(chart[k] for k in BANDS)
    measured = sum(qty[k] for k in (*QTY, "more"))
    check(counts(g["chart_time"], TIMES, n)["unavailable"] == n-priced, "chart timestamps")
    check(counts(g["sale_time"], TIMES, n)["unavailable"] == scales["unavailable"] == n-measured,
          "quote timestamps")
    rises = sum(chart[k] for k in GAINS)
    previous = None
    for key in SETUPS:
        result = case_check(g[key], n, paired, qty, scales, rises)
        if previous is not None:
            stage, cash, eligible, known, gain, raw, matched = result
            for name in ("unpriced", "outside", "different"):
                check(stage[name] == previous[0][name], "size classification")
            check(stage["cost"] >= previous[0]["cost"] and stage["screen"] <= previous[0]["screen"],
                  "cost filter")
            for j, table in enumerate((cash, eligible, known), 1):
                check(table["over"] <= previous[j]["over"] and table["unavailable"] >= previous[j]["unavailable"],
                      "setup monotonicity")
            check(gain["over"] <= previous[4]["over"] and gain["unmatched"] >= previous[4]["unmatched"],
                  "chart monotonicity")
            for q in QTY:
                check(raw[q+"_over"] <= previous[5][q+"_over"] and
                      matched[q+"_over"] <= previous[6][q+"_over"] and
                      matched[q+"_unavailable"] >= previous[6][q+"_unavailable"], "lot monotonicity")
        previous = result


def validate(data):
    exact(data, ("audit", "entries", "retained", "approvals", "pools", *HORIZONS))
    counts(data["audit"], AUDIT)
    rows, entries, n, pools = [data[k] for k in ("retained", "entries", "approvals", "pools")]
    check(all(map(integer, (rows, entries, n, pools))) and rows >= entries >= n >= pools
          and bool(n) == bool(pools), "approval population")
    for h in HORIZONS:
        d = data[h]
        exact(d, (*MODES, "endpoints", "distinct", "largest"))
        for mode, size in zip(MODES, (pools, n-pools, n)):
            group(d[mode], size)
        check(d["all"] == combine([d["first"], d["repeat"]]), "first plus repeat")
        paired = d["all"]["match"].get("paired", 0)
        first = d["first"]["match"].get("paired", 0)
        e, distinct, peak = (d[k] for k in ("endpoints", "distinct", "largest"))
        check(all(map(integer, (e, distinct, peak))) and first <= distinct <= min(e, pools)
              and e <= paired <= e*peak and bool(paired) == bool(distinct) == bool(peak)
              and (not paired or peak <= paired-e+1), "endpoint reuse")
    for mode in MODES:
        a, b = [data[h][mode] for h in HORIZONS]
        for cause in ("tied_anchor", "anchor_history"):
            check(a["match"].get(cause) == b["match"].get(cause), "anchor guard across horizons")
        for case in SETUPS:
            check(a[case]["input"] == b[case]["input"], "entry across horizons")
