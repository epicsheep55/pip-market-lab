"""Compare one positive-sale omission on each fixed path, with and without A carry."""
from bisect import bisect_right
from datetime import datetime, timezone
from decimal import Decimal as D, InvalidOperation, localcontext


EDGES = tuple(datetime(y, m, 1, tzinfo=timezone.utc) for y, m in
              ((2025, 8), (2025, 12), (2026, 4), (2026, 8), (2026, 12)))


def _hour(label):
    if not isinstance(label, str) or len(label) != 17 or not label.endswith(":00Z"):
        raise ValueError("Expected UTC hourly label")
    return datetime.fromisoformat(label)


def _dollars(n):
    return format(n, "f") if n else "0"


def _net(row):
    try:
        debit, credit, net = (D(row[k]) for k in ("debit", "credit", "net"))
    except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid settlement") from exc
    if (not all(n.is_finite() for n in (debit, credit, net))
            or debit <= 0 or credit < 0 or credit - debit != net):
        raise ValueError("Inconsistent sale")
    return credit - debit


def _best(records):
    positives = [r for r in records if r[0] > 0]
    chosen = min(positives, key=lambda r: (-r[0], r[1]), default=None)
    total = sum((r[0] for r in records), D(0))
    gain, exit_at, entry, coin, inherited = chosen or (D(0), "", "", "", False)
    remaining = sum((r[0] for r in records if r[1] != exit_at), D(0))
    if remaining != total - gain:
        raise ValueError("Omission does not reconcile")
    ties = sum(r[0] == gain for r in positives)
    return total, gain, remaining, exit_at, entry, coin, inherited, ties


def _period(records):
    _, gain, left, sale, entry, symbol, inherited, ties = _best(records)
    total, eligible_gain, residual, end, opened, coin, _, count = _best([r for r in records if not r[4]])
    return dict(best=entry, best_symbol=symbol, best_exit=sale, best_net=_dollars(gain),
                less_sale=_dollars(left), eligible_best=_dollars(eligible_gain),
                eligible_less=_dollars(residual), eligible_net=_dollars(total),
                best_inherited=inherited, best_ties=ties, eligible_entry=opened,
                eligible_symbol=coin, eligible_exit=end, eligible_ties=count,
                less_positive=left > 0, eligible_less_positive=residual > 0)


def _path(rows):
    grouped = {k: [] for k in "BCDT"}
    previous = None
    for r in rows:
        d, e, x = (_hour(r.get(k)) for k in ("decision", "entry", "exit"))
        if (not EDGES[0] <= d < e <= x < EDGES[-1] or not r.get("symbol")
                or (previous is not None and d <= previous)):
            raise ValueError("Invalid history boundaries or chronology")
        previous = x
        gain = _net(r)
        if x < EDGES[1]:
            continue
        # Commitments predating B stay inherited even if the opening lands at B.
        sale = gain, r["exit"], r["entry"], r["symbol"], d < EDGES[1]
        grouped["ABCD"[bisect_right(EDGES, x) - 1]].append(sale)
        grouped["T"].append(sale)
    return {p: _period(records) for p, records in grouped.items()}


def analyze(cases, paths):
    if cases.keys() != paths.keys():
        raise ValueError("Path keys do not match original cases")
    result = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for key, original in sorted(cases.items()):
            pair = paths[key]
            if pair["control"] != original:
                raise ValueError("Control differs from original history")
            indexed = {r["decision"]: r for r in original}
            keep = {r["decision"] for r in pair["skip"]}
            if (any(indexed.get(r["decision"]) != r for r in pair["skip"])
                    or any(_hour(d) < EDGES[1] and d not in keep for d in indexed)):
                raise ValueError("Altered sale or omitted training purchase")
            result["|".join(key)] = {name: _path(pair[name]) for name in ("control", "skip")}
    return result
