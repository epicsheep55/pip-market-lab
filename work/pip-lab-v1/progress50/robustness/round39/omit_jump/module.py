"""Omit one supplied nomination-first chain across both feeds, without refills."""
from collections import defaultdict
from decimal import Decimal as D, InvalidOperation, localcontext


FEEDS = ("kucoin", "binance")
METRICS = ("wait", "first", "net24")
GROUPS = ("all", "unmatched")


def _amount(value):
    try:
        x = D(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Missing or malformed amount") from exc
    if not x.is_finite():
        raise ValueError("Nonfinite amount")
    return x


def _read(row):
    feed = row.get("signal")
    micro, d, root = row.get("micro"), row.get("decision"), row.get("root")
    if (feed not in FEEDS or row.get("execution") != feed or micro not in ("0", "200")
            or row.get("window") != "restart" or row.get("mode") != "daily"):
        raise ValueError("Expected matched daily restart sales")
    if (not d or not row.get("symbol") or not isinstance(root, str)
            or root > d or row.get("pair") != ("unshared" if root else "shared")):
        raise ValueError("Inconsistent purchase or dependency root")
    marks = row.get("marks")
    if not isinstance(marks, dict) or set(marks) != {1, 4, 12, 24}:
        raise ValueError("Incomplete sale marks")
    for h, mark in marks.items():
        ids = dict(feed=feed, micro=micro, decision=d, symbol=row["symbol"], horizon=str(h))
        if not isinstance(mark, dict) or any(mark.get(k, v) != v for k, v in ids.items()):
            raise ValueError("Mismatched mark")
    units, o1, c1, net = (_amount(row.get(k)) for k in ("units", "o1", "c1", "net"))
    if min(units, o1, c1) <= 0 or net != _amount(marks[24].get("net")):
        raise ValueError("Invalid original units, prices or endpoint")
    values = (units * (o1 - c1), _amount(marks[1].get("gross")), net)
    return micro, feed, d, root, values


def _gaps(rows):
    total = {g: dict.fromkeys(METRICS, D(0)) for g in GROUPS}
    for _, feed, _, root, values in rows:
        for k, amount in zip(METRICS, values, strict=True):
            delta = amount if feed == "binance" else -amount
            total["all"][k] += delta
            if root:
                total["unmatched"][k] += delta
    return {g: {k: format(x, "f") if x else "0" for k, x in numbers.items()}
            for g, numbers in total.items()}


def _compare(before, after, strict):
    def changed(x, y):
        if strict:
            return (x < 0 < y) or (y < 0 < x)
        return (x > 0, x < 0) != (y > 0, y < 0)
    return {g: {k: changed(D(before[g][k]), D(after[g][k])) for k in METRICS} for g in GROUPS}


def analyze(rows):
    with localcontext() as ctx:
        ctx.prec = 50
        grouped, seen = defaultdict(list), set()
        for row in rows:
            item = _read(row)
            if item[:3] in seen:
                raise ValueError("Duplicate feed decision")
            seen.add(item[:3])
            grouped[item[0]].append(item)
        results = {}
        for micro, records in sorted(grouped.items()):
            if {r[1] for r in records} != set(FEEDS):
                raise ValueError("Missing matched feed")
            roots = sorted({r[3] for r in records if r[3]})
            baseline = _gaps(records)
            removed = {}
            for root in roots:
                omit = [r for r in records if r[3] == root]
                left = _gaps(r for r in records if r[3] != root)
                removed[root] = dict(
                    count=len(omit),
                    removed_by_feed={f: sum(r[1] == f for r in omit) for f in FEEDS},
                    **left, sign_changes=_compare(baseline, left, False),
                    reversals=_compare(baseline, left, True))
            largest = max((r["count"] for r in removed.values()), default=0)
            results[micro] = dict(n_roots=len(roots), largest=largest,
                                  largest_roots=[r for r in roots if removed[r]["count"] == largest],
                                  baseline=baseline, removed=removed)
        return results
