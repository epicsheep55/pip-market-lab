"""Read only operator-supplied anonymous totals. Use Python 3.12 -B -I -S."""
from fractions import Fraction as F
import json
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[3] / "operator"


def require(test, why):
    if not test:
        raise ValueError(why)


def read(name):
    return json.loads((PUBLIC / name).read_text(encoding="utf-8-sig"))


def count(x, cap=None):
    require(type(x) is int and 0 <= x and (cap is None or x <= cap), "inconsistent count")
    return x


def rate(k, n):
    count(k, count(n))
    return F(k, n) if n else None


def overlap(a, b, n):
    count(a, count(n))
    count(b, n)
    return [max(0, a+b-n), min(a, b)]


def funnel(n, reports, skipped, checks, pairs, vetoed=None):
    count(skipped, count(n))
    count(pairs, count(checks, n))
    require(skipped + checks == n, "check and skip counts do not partition rows")
    checked, paired, conditional = rate(checks, n), rate(pairs, n), rate(pairs, checks)
    if conditional is not None:
        require(checked * conditional == paired, "decomposition failed")
    return dict(candidates=n, reports_per_candidate=rate(reports, n),
                checks_per_candidate=checked, pairs_per_candidate=paired,
                pairs_per_check=conditional, report_and_check_bounds=overlap(reports, checks, n),
                vetoes_per_candidate=None if vetoed is None else rate(vetoed, n),
                pair_without_veto_upper=pairs if vetoed is None else min(pairs, n-vetoed))


def historical():
    m = read("Memory.json")
    c = m["counts"]
    require(m["input_matches"] is True and m["write_claim_verified"] is True,
            "unverified historical counter")
    n, r, t, v, s, p = (count(c[k]) for k in
                         ("reference_reviews", "reports", "timeout", "timeout_vetoed", "skips", "pairs"))
    require((n, r, t, v, s, p) == (345, 35, 307, 307, 338, 3), "historical counts changed")
    require("requested" not in c, "reconsider historical check denominator")
    lo, hi = overlap(r, t, n)
    neither = [n-r-t+lo, n-r-t+hi]
    require(neither == [3, 38], "timeout complement is not the report count")
    return dict(reference_reviews=n, reports_per_review=rate(r, n), timeout_per_review=rate(t, n),
                timeout_vetoed_per_tagged=rate(v, t), neither_bounds=neither,
                non_skips=n-s, pairs_per_review=rate(p, n), checks=None, pairs_per_check=None,
                pair_without_veto_upper=min(p, n-v), unexpected_approval=count(c["unexpected_approval"], n))


def before():
    a, b = read("BaselineScans.json")["before"]
    require((a["cycle"], b["cycle"]) == (17664, 17683) and a["at"] < b["at"], "baseline order")
    rows = [funnel(x["candidates"], x["reports"], x["skipped"], x["requested"],
                   x["pairs"], x.get("vetoed")) for x in (a, b)]
    require(rows[0]["reports_per_candidate"] == 0 and rows[0]["pairs_per_check"] is None
            and rows[0]["vetoes_per_candidate"] is None, "outage denominators")
    require(rows[1]["reports_per_candidate"] == rows[1]["pairs_per_check"] == 1
            and rows[1]["checks_per_candidate"] == F(1, 2)
            and rows[1]["vetoes_per_candidate"] == 1, "pre-release denominators")
    require(rows[1]["pair_without_veto_upper"] == 0, "completed pair was vetoed")
    weights = drift([(x["candidates"], x["reports"]) for x in (a, b)])
    require((weights["pooled"], weights["equal"], weights["tv"]) == (F(2,5), F(1,2), F(1,10)),
            "baseline weighting")
    return dict(outage=rows[0], recovery=rows[1], weighting=weights)


def pinned():
    f, g = read("First.json"), read("screens/17738.json")
    require(f["cycle"] == g["cycle"] == 17738 and f["published"] == g["at"],
            "distinct first releases")
    for k in ("skipped", "failed"):
        require(f[k] == g[k], "first totals disagree")
    cf, cg = f["counts"], g["counts"]
    require(all(cf[k] == cg[k] for k in cf if k != "now_ms"), "different first snapshots")
    n, r, q, p = (cf[k] for k in ("candidates", "reports", "requested", "complete"))
    row = g["row_counts"]
    require((n, r, q, p, f["vetoed"]) == (3, 3, 0, 0, 3), "first receipt changed")
    require(row["matched"] == row["reference"] == n and row["approved"] == f["approved"] == 0
            and row.get("preliminary", 0) == 0 and row.get("risk_yes", 0) == 0,
            "first evidence boundary")
    require(g["price_marks"] is True and g["label_totals"] == {"safety": n},
            "price marks are separate from checks")
    require(p + count(f["failed"]) == q and cf["omissions"] + r == n, "first accounting")
    result = funnel(n, r, f["skipped"], q, p, f["vetoed"])
    require(result["pairs_per_check"] is None and result["pairs_per_candidate"] == 0,
            "empty check denominator")
    return result


def drift(rows):
    """Counts (denominator, numerator), with None for unavailable fields. Never impute rows."""
    valid, missing, empty = [], 0, 0
    for n, k in rows:
        if n is None:
            if k is not None:
                count(k, 3)
            missing += 1
            continue
        count(n, 3)
        if k is not None:
            count(k, n)
        if n:
            valid.append((n, k))
        else:
            empty += 1
    m = len(valid)
    total = sum(n for n, _ in valid)
    unknown = sum(k is None for _, k in valid)
    base = dict(observed_positive=m, units=total, missing_base=missing, empty=empty,
                missing_numerator=unknown)
    if not m:
        return dict(base, pooled=None, equal=None, tv=None, gap_bounds=None)
    # Each cycle contributes d_i * x_i to the gap, x_i between 0 and 1.
    # For a missing numerator both endpoints are attainable with whole counts.
    tv = gap_lo = gap_hi = pooled = equal = F(0)
    for n, k in valid:
        delta = F(n, total) - F(1, m)
        tv += abs(delta) / 2
        if k is None:
            gap_lo += min(0, delta)
            gap_hi += max(0, delta)
        else:
            pooled += F(k, total)
            equal += F(k, n*m)
            gap_lo += delta * F(k, n)
            gap_hi += delta * F(k, n)
    require(-tv <= gap_lo <= gap_hi <= tv, "invalid total-variation bound")
    if not unknown:
        require(gap_lo == gap_hi == pooled-equal, "gap accounting")
    return dict(base, pooled=None if unknown else pooled, equal=None if unknown else equal,
                tv=tv, gap_bounds=[gap_lo, gap_hi])


def challenges():
    require(overlap(35, 307, 345) == [0, 35], "unsupported joint inference")
    require(rate(0, 0) is None and rate(0, 3) == 0, "empty base treated as failed")
    require(drift([(0, 0), (0, None)])["tv"] is None, "all empty")
    missing = drift([(None, None), (3, None), (1, 1), (0, 0)])
    require(missing["pooled"] is None and missing["gap_bounds"] == [-F(1,4), 0]
            and missing["empty"] == missing["missing_base"] == missing["missing_numerator"] == 1,
            "missing denominator, numerator and empty cycle conflated")
    # Two baseline cycles contribute report rates. Only one contributes pair-per-check.
    require(drift([(0, 0), (1, 1)])["equal"] == 1, "undefined completion rate averaged as zero")
    require(drift([(None, None), (0, 0)])["equal"] is None, "unknown requests")
    for bad in ((0, 1), (4, 1), (1, True), (-1, 0), (1, 2)):
        try:
            drift([bad])
        except ValueError:
            continue
        raise ValueError("accepted invalid counts")
    # Every unordered denominator profile of 12 nonempty cycles under cap three.
    vmax, tested = F(0), 0
    for ones in range(13):
        for twos in range(13-ones):
            sizes = [1]*ones + [2]*twos + [3]*(12-ones-twos)
            total = sum(sizes)
            both = drift([(n, None) for n in sizes])
            tv = both["tv"]
            require(both["gap_bounds"] == [-tv, tv], "inexact two-sided bound")
            for sign in (-1, 1):
                result = drift([(n, n if sign*(12*n-total) > 0 else 0) for n in sizes])
                require(result["pooled"]-result["equal"] == sign*tv, "extreme not attained")
            vmax = max(tv, vmax)
            tested += 1
    require(tested == 91 and vmax == F(4, 15), "cap-three maximum")
    return dict(cap3_positive_12_profiles=tested, max_abs_gap=vmax)


def verify():
    return dict(memory=historical(), **before(), first=pinned(), bounds=challenges())


if __name__ == "__main__":
    print(json.dumps(verify(), default=str, sort_keys=True))
