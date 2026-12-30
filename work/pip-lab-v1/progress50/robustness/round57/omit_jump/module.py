"""Separate recorded gross and modeled costs after each block's own exclusion."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D, InvalidOperation, localcontext


BLOCKS = "ABCD"
EDGES = tuple(datetime(y, m, 1, tzinfo=timezone.utc) for y, m in
              ((2025, 8), (2025, 12), (2026, 4), (2026, 8), (2026, 12)))


def _amount(row, k):
    try:
        x = D(row[k])
    except (TypeError, InvalidOperation, ValueError, KeyError) as exc:
        raise ValueError("Invalid or absent " + k) from exc
    if not x.is_finite():
        raise ValueError("Nonfinite " + k)
    return x


def _dollars(n):
    return format(n, "f") if n else "0"


def _summarize(rows):
    by_coin = defaultdict(D)
    for symbol, _, net in rows:
        by_coin[symbol] += net
    leader = min((s for s, n in by_coin.items() if n > 0),
                 key=lambda s: (-by_coin[s], s), default="")
    gross = cost = retained_gross = retained_cost = retained_net = D(0)
    wins = losses = 0
    for symbol, raw, net in rows:
        gross += raw
        cost += raw - net
        if symbol != leader:
            retained_gross += raw
            retained_cost += raw - net
            retained_net += net
            wins += net > 0
            losses += net < 0
    if (retained_gross - retained_cost != retained_net
            or gross - cost - by_coin.get(leader, D(0)) != retained_net):
        raise ValueError("Gross, cost and retained net do not reconcile")
    return dict(gross=_dollars(gross), cost=_dollars(cost), retained_gross=_dollars(retained_gross),
                retained_cost=_dollars(retained_cost), retained_net=_dollars(retained_net),
                retained_wins=wins, retained_losses=losses)


def analyze(cases):
    out = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for key, sales in sorted(cases.items()):
            _, feed, micro = key
            buckets = {k: [] for k in BLOCKS}
            previous = None
            for r in sales:
                expected = dict(window="full", feed=feed, signal=feed, execution=feed, micro=micro, mode="daily")
                if any(r.get(k, v) != v for k, v in expected.items()):
                    raise ValueError("Wrong history")
                stamp = r.get("exit")
                if (not isinstance(stamp, str) or len(stamp) != 17
                        or not stamp.endswith(":00Z") or not r.get("symbol")):
                    raise ValueError("Incomplete settlement")
                t = datetime.fromisoformat(stamp)
                if not EDGES[0] <= t < EDGES[-1] or (previous is not None and previous >= t):
                    raise ValueError("Invalid settlement order or window")
                previous = t
                debit, credit, net, gross = (_amount(r, k) for k in ("debit", "credit", "net", "gross"))
                if debit <= 0 or credit < 0 or credit - debit != net or gross < net:
                    raise ValueError("Invalid gross or settlement amounts")
                buckets[BLOCKS[bisect_right(EDGES, t) - 1]].append((r["symbol"], gross, net))
            out["|".join(key)] = {k: _summarize(rows) for k, rows in buckets.items()}
    return out
