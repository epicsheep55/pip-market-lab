"""Separate timing of funded purchases from their recorded exit contributions."""
from datetime import datetime, timedelta
from decimal import Decimal as D

H = timedelta(hours=1)
START = {w: datetime.fromisoformat(t) for w, t in
         (("full", "2025-08-01T00:00Z"), ("restart", "2026-08-01T00:00Z"))}
END = datetime.fromisoformat("2026-12-01T00:00Z")
ZERO = D(0)


def utc(text):
    t = datetime.fromisoformat(text)
    if t.utcoffset() != timedelta(0) or t.minute or t.second or t.microsecond:
        raise ValueError("Expected a whole UTC hour")
    return t


def horizon(text):
    name = text.lower()
    if name in ("1", "2", "3", "1d", "2d", "3d"):
        return 24 * int(name[0])
    if name in ("24", "48", "72", "24h", "48h", "72h"):
        return int(name[:2])
    raise ValueError("Unknown fixed hold")


def audit(key, case, best):
    hold, window, feed, micro = key
    hours = horizon(hold)
    left, right = utc(best["start"]), utc(best["end"])
    if not START[window] <= left < right <= END or right - left != 168 * H:
        raise ValueError("Expected a fully observed 168-hour interval")
    prior = None
    cash = D(8)
    inside, outside, carried, pending = [], [], [], []
    at_left = at_right = 0
    for s in case["sales"]:
        if any(s.get(k, v) != v for k, v in (("window", window), ("feed", feed), ("micro", micro))):
            raise ValueError("Sale from another ledger")
        decision, entry, end = (utc(s[k]) for k in ("decision", "entry", "exit"))
        if (not START[window] <= decision < entry <= end < END or decision.hour % 6
                or entry != decision + H or entry + hours * H >= END
                or (prior is not None and decision <= prior)):
            raise ValueError("Impossible chronology or overlapping exposure")
        prior = end
        stop = s["reason"] == "stop"
        if not ((stop and end < entry + hours * H)
                or (s["reason"] == "time" and end == entry + hours * H)):
            raise ValueError("Invalid stop or expiry")
        debit, credit, net = (D(s[k]) for k in ("debit", "credit", "net"))
        if (not all(x.is_finite() for x in (debit, credit, net))
                or not ZERO < debit <= cash or credit < ZERO or net != credit - debit):
            raise ValueError("Unfunded or inconsistent sale")
        cash = cash - debit + credit
        if cash != D(s["settled"]):
            raise ValueError("Settlement mismatch")
        at_left += end == left
        at_right += end == right
        if entry < right <= end:
            pending.append(debit)
        if left <= end < right:
            inside.append((net, stop))
            if entry < left:
                carried.append((net, stop))
        else:
            outside.append((net, stop))
    if len(carried) > 1 or len(pending) > 1:
        raise ValueError("More than one position at a boundary")
    def total(items):
        return sum((net for net, _ in items), ZERO)
    def stopped(items):
        return [x for x in items if x[1]]
    net = total(inside)
    if (net != D(best["net"]) or len(inside) != int(best["count"]) or int(best["ties"]) < 1
            or cash != D(case["cash"]) or cash - D(8) != net + total(outside)):
        raise ValueError("Interval or account totals differ")
    return dict(n=len(inside), net=format(net, "f"), stops=len(stopped(inside)),
                stop_net=format(total(stopped(inside)), "f"), inherited=len(carried),
                inherited_net=format(total(carried), "f"), inherited_stops=len(stopped(carried)),
                inherited_stop_net=format(total(stopped(carried)), "f"),
                own_net=format(net - total(carried), "f"),
                exit_at_start=at_left, exit_at_end=at_right, open_at_end=len(pending),
                open_debit=format(sum(pending, ZERO), "f"), outside_stops=len(stopped(outside)),
                outside_stop_net=format(total(stopped(outside)), "f"))


def analyze(cases, best):
    if not cases or set(cases) != set(best):
        raise ValueError("Case and interval keys must agree")
    return {"|".join(key): audit(key, cases[key], best[key]) for key in sorted(cases)}
