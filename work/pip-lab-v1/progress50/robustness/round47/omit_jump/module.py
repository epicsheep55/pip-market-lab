"""One fixed settlement block omitted at a time. All amounts are net dollars."""
from bisect import bisect_right
from datetime import datetime, timezone
from decimal import Decimal as D, InvalidOperation, localcontext


LABELS = "ABCD"
EDGES = tuple(datetime(y, m, 1, tzinfo=timezone.utc) for y, m in
              ((2025, 8), (2025, 12), (2026, 4), (2026, 8), (2026, 12)))
RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")


def _money(r, field):
    try:
        result = D(r[field])
    except (InvalidOperation, TypeError, ValueError, KeyError) as exc:
        raise ValueError("Missing or invalid " + field) from exc
    if not result.is_finite():
        raise ValueError("Nonfinite " + field)
    return result


def _text(x):
    return format(x, "f") if x else "0"


def _account(rows):
    net = dict.fromkeys(LABELS, D(0))
    omitted = dict.fromkeys(LABELS, D(0))
    last, cash = None, D(8)
    for row in rows:
        stamp = row.get("exit")
        if not isinstance(stamp, str) or len(stamp) != 17 or not stamp.endswith(":00Z"):
            raise ValueError("Missing or invalid UTC settlement hour")
        t = datetime.fromisoformat(stamp)
        if not EDGES[0] <= t < EDGES[-1] or (last is not None and t <= last):
            raise ValueError("Settlement outside window or out of sequence")
        last = t
        label = LABELS[bisect_right(EDGES, t) - 1]
        debit, credit, recorded, settled = (_money(row, k) for k in ("debit", "credit", "net", "settled"))
        gain = credit - debit
        cash += gain
        if debit <= 0 or credit < 0 or gain != recorded or cash != settled:
            raise ValueError("Recorded gain or original balance disagrees")
        net[label] += gain
        for skip in LABELS:
            if skip != label:
                omitted[skip] += gain

    total = cash - D(8)
    if sum(net.values()) != total or any(omitted[k] != total - net[k] for k in LABELS):
        raise ValueError("Block residuals failed to reconcile")
    best = max((k for k in LABELS if net[k] > 0), key=net.get, default="")
    positive = sum(x > 0 for x in net.values())
    return dict(best=best, best_net=_text(net.get(best, D(0))),
                remaining=_text(omitted.get(best, total)),
                residuals={k: _text(v) for k, v in omitted.items()},
                surviving=sum(x > 0 for x in omitted.values()),
                positive_blocks=positive, all_positive=positive == len(LABELS),
                mixed_sign=positive > 0 and any(x < 0 for x in net.values()))


def analyze(cases):
    """Coverage is verified by the supplier. Separate restarts never enter full nets."""
    result = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for (rule, window, feed, micro), rows in sorted(cases.items()):
            if (rule not in RULES or window not in ("full", "restart")
                    or feed not in ("kucoin", "binance") or micro not in ("0", "200")):
                raise ValueError("Unrecognized account")
            if window == "full":
                result["|".join((rule, feed, micro))] = _account(rows)
    return result
