"""Independent mathematical oracle for PIP-50. No I/O and no app or study imports."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil, isfinite

VETO = frozenset(("RUG_GUARD", "MACRO_CHIEF"))
SEVEN = VETO | frozenset(("MIGRATION", "LIQUIDITY_WARDEN", "SNIPER_EXEC", "POSITION_SIZER", "EXIT_MANAGER"))
EIGHT = SEVEN | {"DEV_WATCHER"}
OPTIONAL = frozenset(("VOLUME_ANALYST", "WHALE_TRACKER", "X_SENTIMENT", "TG_SCANNER"))
HORIZONS = {"early": (900, 1500), "late": (2700, 3300)}
# Minimal price ratios that yield integer proceeds one microdollar above fixed costs.
LIMITS = {"standard": F(15655025, 15438062), "stress": F(1264802, 1227631)}


def rational(x):
    if isinstance(x, F):
        return x
    if type(x) not in (float, int, str) or type(x) is float and not isfinite(x):
        raise ValueError("invalid numeric input")
    return F(str(x))


def mid(values):
    s = sorted(values)
    return F(s[(len(s) - 1) // 2] + s[len(s) // 2], 2) if s else None


def ppm(ratio):
    return (ratio.numerator - ratio.denominator) * 1_000_000 // ratio.denominator


def paid(ratio, name):
    # Entirely integer comparison, independent of the charging implementation.
    limit = LIMITS[name]
    return ratio.numerator * limit.denominator >= limit.numerator * ratio.denominator


@dataclass(frozen=True)
class Review:
    key: tuple
    clock: F
    stamp: F
    cycle: int
    mark: F
    votes: frozenset
    approved: bool

    def strong(self):
        return SEVEN <= self.votes

    def order(self):
        return self.clock, self.cycle, self.key


def review(row):
    try:
        p = Review(tuple(row["pool"]), rational(row["at"]), rational(row["time"]), row["cycle"],
                   rational(row["price"]), frozenset(row["yes"]), row["approved"])
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    valid = (row["history"] is True and type(p.cycle) is int and p.cycle > 0 and
             0 <= p.clock - p.stamp <= 90 and p.mark > 0)
    return p if valid else None


def anchors(rows, cutoff):
    by_key = defaultdict(list)
    for item in rows:
        if item.clock < cutoff:
            by_key[item.key].append(item)
    starts = [min(pool, key=Review.order) for pool in by_key.values()]
    starts.sort(key=Review.order)
    groups = {"strong": [s for s in starts if s.strong()], "other": [s for s in starts if not s.strong()]}
    groups["other_veto"] = [s for s in groups["other"] if VETO <= s.votes]
    both = set(s.cycle for s in groups["strong"]) & set(s.cycle for s in groups["other"])
    pairs = {n: tuple(next(s for s in groups[t] if s.cycle == n) for t in ("strong", "other"))
             for n in sorted(both)}
    suppressed = sum(1 for s in groups["other"] if any(v.strong() and s.order() < v.order()
                                                     for v in by_key[s.key]))
    return groups, pairs, suppressed


def prepare(rows, begin, end):
    # Rows already passed the public parser. A cycle–asset key can repeat on different pools.
    rows = [r for r in rows if begin <= r["at"] < end]
    multiplicity = Counter((row["cycle"], row["pool"][0]) for row in rows)
    repeated = sum(n for n in multiplicity.values() if n > 1)
    reviews = [review(r) for r in rows if multiplicity[(r["cycle"], r["pool"][0])] == 1]
    qualified = [r for r in reviews if r is not None]
    quotes = defaultdict(set)
    for v in qualified:
        quotes[(v.key, v.stamp)].add(v.mark)
    conflicted = {key for (key, _), values in quotes.items() if len(values) > 1}
    clean = [r for r in qualified if r.key not in conflicted]
    prior, old, _ = anchors(qualified, begin + 3300)
    groups, pairs, suppressed = anchors(clean, begin + 3300)
    ordered = sorted([F(begin), F(end)] + [r.clock for r in clean])
    gap = max(right - left for left, right in zip(ordered, ordered[1:]))
    info = {"seen": len(rows), "duplicate_rows": repeated, "ineligible_rows": reviews.count(None),
            "conflicted_pools": len(conflicted), "conflicted_rows": len(qualified) - len(clean),
            "prior_strong": len(prior["strong"]), "prior_other": len(prior["other"]),
            "prior_pairs": len(old), "lost_pair_cycles": len(old.keys() - pairs.keys()),
            "replaced_pairs": sum(old[k] != pairs[k] for k in old.keys() & pairs.keys()),
            "suppressed_strong": suppressed, "gap_seconds": ceil(gap), "clean": len(clean)}
    info["paired_affected"] = info["lost_pair_cycles"] + info["replaced_pairs"]
    return clean, groups, pairs, info


def after(first, second):
    return (first.key == second.key and first.cycle < second.cycle and first.clock < second.clock
            and first.stamp < second.stamp)


def path(anchor, records):
    # Independent search over all candidate baselines and all endpoints, selecting by review order.
    valid = (p for p in records if after(anchor, p) and 60 <= p.stamp - anchor.clock <= 480)
    base = min(valid, key=Review.order, default=None)
    result = {"start": anchor, "base": base}
    for label, (lo, hi) in HORIZONS.items():
        if base is None:
            result[label] = None
        else:
            end = (p for p in records if after(base, p) and lo <= p.stamp - base.stamp <= hi)
            result[label] = min(end, key=Review.order, default=None)
    return result


def ratio(p, horizon):
    return None if p[horizon] is None else p[horizon].mark / p["base"].mark


def moves(paths, horizon):
    values = [r for p in paths if (r := ratio(p, horizon)) is not None]
    n = len(paths)
    missing = n - len(values)
    absent = sum(p["base"] is None for p in paths)
    result = dict(starts=n, baselines=n - absent, missing_baseline=absent, missing_endpoint=missing - absent,
                  observed=len(values), missing=missing, positive=sum(v > 1 for v in values),
                  negative=sum(v < 1 for v in values), equal=values.count(1),
                  median_ppm=mid([ppm(v) for v in values]), coverage=F(len(values), n) if n else None)
    for name in LIMITS:
        passed = sum(paid(r, name) for r in values)
        result[name] = dict(observed_pass=passed, all_fail=passed, all_pass=passed + missing,
                            observed_rate=F(passed, len(values)) if values else None)
    return result


def compare(pairs, horizon):
    usable = [(s, o) for s, o in pairs if s[horizon] is not None and o[horizon] is not None]
    signs = [ratio(s, horizon) - ratio(o, horizon) for s, o in usable]
    n = len(pairs)
    result = dict(starts=n, observed=len(usable), missing=n - len(usable),
                  no_strong=sum(s[horizon] is None and o[horizon] is not None for s, o in pairs),
                  no_other=sum(o[horizon] is None and s[horizon] is not None for s, o in pairs),
                  neither=sum(o[horizon] is None and s[horizon] is None for s, o in pairs),
                  wins=sum(x > 0 for x in signs), losses=sum(x < 0 for x in signs), ties=signs.count(0),
                  worst_losses=n - sum(x >= 0 for x in signs), coverage=F(len(usable), n) if n else None)
    for label in ("base", horizon):
        gaps = [abs(s[label].stamp - o[label].stamp) for s, o in pairs
                if s[label] is not None and o[label] is not None]
        result[label] = {"both": len(gaps), "gt120": sum(g > 120 for g in gaps), "median": mid(gaps)}
    return result


def evaluate(rows, begin=0):
    clean, groups, pairs, info = prepare(rows, begin, begin + 7200)
    paths = {x: path(x, clean) for x in groups["strong"] + groups["other"]}
    analyses = {}
    for k, members in groups.items():
        flags = {"starts": len(members), "raw_ten": sum(len(x.votes) >= 10 for x in members),
                 "mandatory_eight": sum(EIGHT <= x.votes for x in members),
                 "all_required_and_ten": sum(EIGHT <= x.votes and len(x.votes) >= 10 for x in members),
                 "approvals": sum(x.approved for x in members)}
        analyses[k] = dict(flags, **{h: moves([paths[x] for x in members], h) for h in HORIZONS})
    paired = [(paths[s], paths[o]) for s, o in pairs.values()]
    return dict(info=info, groups=analyses, pairs={h: compare(paired, h) for h in HORIZONS})


def requirements(periods):
    """Period records are counts. No pooling of five-period conditions across halves."""
    if len(periods) != 10:
        raise ValueError("ten windows required")
    reasons = []
    for i, p in enumerate(periods):
        tests = {"no strong": p["strong"] > 0, "integrity": p["integrity"] is True,
                 "absence": p["gap"] <= 180, "conflict": p["conflict"] == 0}
        reasons += [(i, key) for key, passed in tests.items() if not passed]
    for start in (0, 5):
        total = lambda k: sum(q[k] for q in periods[start:start + 5])
        n, m = total("strong"), total("pairs")
        checks = {"strong size": n >= 50, "pair size": m >= 30,
                  "strong coverage": n > 0 and 5 * total("strong_known") >= 4 * n,
                  "pair coverage": m > 0 and 5 * total("pair_known") >= 4 * m,
                  "stress majority": 2 * total("stress") > n, "win majority": 2 * total("wins") > m}
        reasons += [("first" if start == 0 else "last", k) for k, passed in checks.items() if not passed]
    return reasons
