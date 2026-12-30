"""Aggregate-only checks. No file access. The caller supplies study summaries, never records."""
from fractions import Fraction
import math

BASE = 1798416000
GROUPS = ("strong", "other", "both_other")
HORIZONS = ("primary", "secondary")
EXCLUDED = {"duplicate", "reference_or_other", "other_roster", "invalid_evidence", "invalid_lookback",
            "incomplete_file_tail", "unreadable_line", "unlocated"}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def number(x):
    return type(x) is int and x >= 0


def counts(d, labels, limit=None):
    for key in labels.split():
        require(number(d[key]) and (limit is None or d[key] <= limit), "count " + key)


def rate(actual, n, d):
    require((d == 0 and actual is None) or
            (d > 0 and type(actual) in (float, int) and actual == n / d), "incorrect ratio")


def timing(gap, paired):
    counts(gap, "available over_120", paired)
    require(gap["available"] == paired, "timing pairs")
    median = gap["median_seconds"]
    if paired == 0:
        require(median is None, "missing timing median")
        return
    require(type(median) in (int, float) and 0 <= median <= 7290, "timing median")
    tail = 2 * gap["over_120"] - paired
    if tail:
        require((median > 120) == (tail > 0), "timing median versus count")


def singles(g):
    counts(g, "starts")
    n = g["starts"]
    counts(g, "baselines no_baseline ten_or_more all_eight approved", n)
    require(g["baselines"] + g["no_baseline"] == n and
            g["approved"] <= min(g["ten_or_more"], g["all_eight"]), "start accounting")
    for window in HORIZONS:
        a = g[window]
        counts(a, "priced missing missing_after_baseline up down equal", n)
        known = a["priced"]
        require(known + a["missing"] == n and known + a["missing_after_baseline"] == g["baselines"] and
                a["up"] + a["down"] + a["equal"] == known, "single counts")
        rate(a["priced_ratio"], known, n)
        med = a["median_ppm"]
        if not known:
            require(med is None, "unknown median")
        else:
            require(type(med) in (int, float, str), "median type")
            value = Fraction(str(med))
            require(value >= -1_000_000 and (value * 2).denominator == 1 and
                    (known % 2 == 0 or value.denominator == 1), "integer ppm median")
            if 2 * a["down"] > known:
                require(value < 0, "median sign")
            if 2 * a["down"] < known:
                require(value >= 0, "median sign")
            if 2 * a["equal"] > known:
                require(value == 0, "median zero")
        for label in ("standard", "stress"):
            hurdle = a[label]
            counts(hurdle, "cleared", a["up"])
            passed = hurdle["cleared"]
            rate(hurdle["priced_share"], passed, known)
            rate(hurdle["low"], passed, n)
            rate(hurdle["high"], passed + n - known, n)
        require(a["stress"]["cleared"] <= a["standard"]["cleared"], "cost nesting")


def check_pair(p, strong, other):
    counts(p, "starts paired_baselines")
    n = p["starts"]
    require(n <= min(strong["starts"], other["starts"]), "pair supply")
    require(max(0, n - strong["no_baseline"] - other["no_baseline"]) <= p["paired_baselines"] <=
            min(n, strong["baselines"], other["baselines"]), "baseline overlap")
    timing(p["baseline_gap"], p["paired_baselines"])
    for window in HORIZONS:
        x = p[window]
        counts(x, "priced missing wins ties losses losses_including_missing", n)
        known = x["priced"]
        require(max(0, n - strong[window]["missing"] - other[window]["missing"]) <= known <=
                min(p["paired_baselines"], strong[window]["priced"], other[window]["priced"]), "priced pair overlap")
        require(known + x["missing"] == n and x["wins"] + x["ties"] + x["losses"] == known and
                x["losses_including_missing"] == x["losses"] + x["missing"], "comparison counts")
        rate(x["priced_ratio"], known, n)
        rate(x["low"], x["wins"], n)
        rate(x["high"], x["wins"] + n - known, n)
        timing(x["end_gap"], known)


def verify(q, index):
    require(number(index) and index < 10 and q["start"] == BASE + index * 7200 and
            q["end"] == q["start"] + 7200, "two-hour block")
    counts(q, "scanned history_missing time_or_price conflicted_pools conflicted_rows eligible pools "
              "max_gap_seconds starts other_then_strong")
    ex = q["excluded"]
    require(set(ex) <= EXCLUDED and all(number(v) and v > 0 for v in ex.values()), "exclusion labels")
    integrity = not q["history_missing"] and set(ex) <= {"reference_or_other", "other_roster"}
    require(q["integrity"] is integrity, "integrity flag")
    require(q["scanned"] == q["history_missing"] + q["time_or_price"] + q["conflicted_rows"] + q["eligible"],
            "row accounting")
    require(2 * q["conflicted_pools"] <= q["conflicted_rows"] and
            bool(q["conflicted_pools"]) == bool(q["conflicted_rows"]), "conflict accounting")
    require(math.ceil(7200 / (q["eligible"] + 1)) <= q["max_gap_seconds"] <= 7200, "gap bound")
    require(q["starts"] <= q["pools"] <= q["eligible"] and bool(q["pools"]) == bool(q["eligible"]),
            "pool count")
    if not q["starts"]:
        require(q["max_gap_seconds"] >= 3300, "gap before first eligible record")
    for k in GROUPS:
        singles(q[k])
    s, o, v = (q[k] for k in GROUPS)
    require(q["starts"] == s["starts"] + o["starts"] and q["other_then_strong"] <= o["starts"], "group split")
    require(o["all_eight"] == o["approved"] == 0, "other starts cannot meet all requirements")
    left = o["starts"] - v["starts"]
    for k in ("starts", "baselines", "no_baseline", "ten_or_more", "all_eight", "approved"):
        require(0 <= o[k] - v[k] <= left, "other-veto subset")
    for h in HORIZONS:
        for k in ("priced", "missing", "missing_after_baseline", "up", "down", "equal"):
            require(0 <= o[h][k] - v[h][k] <= left, "other-veto outcome subset")
        for label in ("standard", "stress"):
            require(0 <= o[h][label]["cleared"] - v[h][label]["cleared"] <=
                    o[h]["priced"] - v[h]["priced"], "other-veto cost subset")
    check_pair(q["paired"], s, o)
    prior = q["pre_conflict"]
    counts(prior, "starts strong paired paired_affected")
    removed = prior["starts"] - q["starts"]
    require(0 <= prior["strong"] - s["starts"] <= removed <= q["conflicted_pools"], "start replacement bound")
    require(prior["paired"] <= min(prior["strong"], prior["starts"] - prior["strong"]) and
            0 <= prior["paired"] - q["paired"]["starts"] <= prior["paired_affected"] <=
            min(prior["paired"], removed), "pair replacement bound")
    return True


def half(blocks):
    require(len(blocks) == 5, "five periods required")
    s, p = [b["strong"] for b in blocks], [b["paired"] for b in blocks]
    n, m = sum(x["starts"] for x in s), sum(x["starts"] for x in p)
    h, j = sum(x["primary"]["priced"] for x in s), sum(x["primary"]["priced"] for x in p)
    wins = sum(x["primary"]["wins"] for x in p)
    stress = sum(x["primary"]["stress"]["cleared"] for x in s)
    tests = {"strong_count": n >= 50, "pair_count": m >= 30,
             "strong_coverage": bool(n and Fraction(h, n) >= Fraction(4, 5)),
             "pair_coverage": bool(m and Fraction(j, m) >= Fraction(4, 5)),
             "above_stress": stress > n // 2, "pair_wins": wins > m // 2,
             "every_period": min(x["starts"] for x in s) > 0,
             "without_conflicts": sum(x["conflicted_pools"] for x in blocks) == 0,
             "timely": max(x["max_gap_seconds"] for x in blocks) <= 180,
             "data_integrity": all(x["integrity"] is True for x in blocks)}
    return dict(strong=n, matched=m, priced_strong=h, priced_pairs=j, wins=wins, stress=stress,
                tests=tests, all_met=all(tests.values()))
