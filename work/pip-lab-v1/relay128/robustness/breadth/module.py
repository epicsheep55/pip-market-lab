"""Paired recorded fee cases. Reuse supplied strongest intervals without repricing."""
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext


def _money(value):
    return format(value, "f")


def _index(case):
    rows = {}
    decisions = set()
    for r in case["sales"]:
        key = r["decision"], r["symbol"], r["entry"]
        if not all(key) or key[0] in decisions:
            raise ValueError("missing or duplicate purchase")
        net = D(r["credit"]) - D(r["debit"])
        if not net.is_finite() or net != D(r["net"]):
            raise ValueError("unverified net amount")
        decisions.add(key[0])
        rows[key] = r
    if D(case["cash"]) != D(8) + _sum(rows, rows):
        raise ValueError("closing balance disagrees with settlements")
    return rows


def _sum(rows, keys):
    return sum((D(rows[k]["net"]) for k in keys), D(0))


def _clock(label):
    return datetime.strptime(label, "%Y-%m-%dT%H:%MZ")


def _inside(rows, interval):
    start, end = interval["start"], interval["end"]
    if _clock(end) - _clock(start) != timedelta(hours=168):
        raise ValueError("expected seven complete UTC days")
    return {k for k, r in rows.items() if start <= r["exit"] < end}


def _pair(base, high, first, second):
    a, b = _index(base), _index(high)
    common = a.keys() & b.keys()
    lots = {k for k in common if D(a[k]["units"]) != D(b[k]["units"])}
    exits = {k for k in common if a[k]["exit"] != b[k]["exit"]}
    reasons = {k for k in common if a[k]["reason"] != b[k]["reason"]}
    other = {k for k in common if any(D(a[k][field]) != D(b[k][field]) for field in ("buy", "sell"))}
    unchanged = common - (lots | exits | reasons | other)
    changed = common - unchanged
    cash_delta = D(high["cash"]) - D(base["cash"])
    unchanged_delta = _sum(b, unchanged) - _sum(a, unchanged)
    changed_delta = _sum(b, changed) - _sum(a, changed)
    membership_delta = _sum(b, b.keys()-common) - _sum(a, a.keys()-common)
    if unchanged_delta + changed_delta + membership_delta != cash_delta:
        raise ValueError("fee attribution disagreement")

    base_keys = _inside(a, first)
    high_keys = _inside(b, second)
    frozen_keys = _inside(b, first)
    first_net = _sum(a, base_keys)
    second_net = _sum(b, high_keys)
    frozen_net = _sum(b, frozen_keys)
    reverse_net = _sum(a, _inside(a, second))
    for keys, net, window in ((base_keys, first_net, first), (high_keys, second_net, second)):
        if net != D(window["net"]) or len(keys) != int(window["count"]):
            raise ValueError("interval does not match recorded sales")
    shift = (_clock(second["start"]) - _clock(first["start"])) // timedelta(hours=1)
    if (second_net < frozen_net or first_net < reverse_net
            or (shift > 0 and second_net == frozen_net) or (shift < 0 and first_net == reverse_net)):
        raise ValueError("cross-check contradicts strongest interval or earliest tie")
    base_less = D(base["cash"]) - max(first_net, D(0))
    higher_less = D(high["cash"]) - max(second_net, D(0))
    frozen_less = D(high["cash"]) - max(frozen_net, D(0))
    return dict(
        base_start=first["start"], higher_start=second["start"], window_moved=shift != 0,
        shift_hours=shift, base_start_still_best=second_net == frozen_net,
        common_entries=len(common), base_only=len(a)-len(common), higher_only=len(b)-len(common),
        changed_lots=len(lots), changed_exits=len(exits), changed_reasons=len(reasons),
        unchanged_terms=len(unchanged), changed_terms=len(changed),
        cash_delta=_money(cash_delta), unchanged_delta=_money(unchanged_delta),
        changed_delta=_money(changed_delta), membership_delta=_money(membership_delta),
        base_best_net=_money(first_net), higher_best_net=_money(second_net),
        higher_on_base_net=_money(frozen_net), higher_on_base_count=len(frozen_keys),
        higher_on_base_delta=_money(frozen_net-first_net), base_on_higher_net=_money(reverse_net),
        reselection_delta=_money(second_net-frozen_net),
        base_less_cash=_money(base_less), higher_less_cash=_money(higher_less),
        higher_on_base_less_cash=_money(frozen_less),
        base_residual=_money(base_less-8), higher_residual=_money(higher_less-8),
        higher_on_base_residual=_money(frozen_less-8))


def analyze(cases, best):
    if set(cases) != set(best):
        raise ValueError("incomplete interval coverage")
    result = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for group in sorted({k[:3] for k in cases}):
            if {k[3] for k in cases if k[:3] == group} != {"0", "200"}:
                raise ValueError("missing matching charge")
            a, b = group + ("0",), group + ("200",)
            result["|".join(group)] = _pair(cases[a], cases[b], best[a], best[b])
    return result
