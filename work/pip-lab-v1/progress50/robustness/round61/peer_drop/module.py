"""Match execution histories holding the nomination source fixed. Signs are K − B."""
from bisect import bisect_left
from decimal import Decimal as D, localcontext


def _money(amount):
    return format(amount, "f") if amount else "0"


def _index(rows):
    result = {r["decision"]: r for r in rows}
    if len(result) != len(rows):
        raise ValueError("Repeated decision")
    return result


def _ledger(case):
    reviews, sales = _index(case["reviews"]), _index(case["sales"])
    if {d for d, r in reviews.items() if r["status"] == "bought"} != set(sales):
        raise ValueError("Purchase membership disagrees with reviews")
    last_exit, net = "", {}
    for d, sale in sorted(sales.items()):
        if sale["symbol"] != reviews[d]["symbol"] or not last_exit < d < sale["entry"] <= sale["exit"]:
            raise ValueError("Inconsistent sale or overlapping lot")
        last_exit = sale["exit"]
        value = D(sale["credit"]) - D(sale["debit"])
        if not value.is_finite() or value != D(sale["net"]) or D(sale["units"]) <= 0:
            raise ValueError("Unverified sale terms")
        net[d] = value
    if D(8) + sum(net.values()) != D(case["cash"]):
        raise ValueError("Closing cash mismatch")
    return reviews, sales, net


def _terms(sale):
    return {field: sale[field] for field in ("units", "exit", "reason", "net")}


def _panel(k, b):
    reviews, sales, nets = zip(_ledger(k), _ledger(b))
    if {d: r["symbol"] for d, r in reviews[0].items()} != {d: r["symbol"] for d, r in reviews[1].items()}:
        raise ValueError("Nomination histories differ")
    times = [sorted(book) for book in sales]
    common = set(sales[0]) & set(sales[1])
    names = ("kucoin", "binance")
    same_delta = changed_delta = D(0)
    only_net, only_n = [D(0), D(0)], [0, 0]
    changed, exclusive, roots = [], [], {}
    for d in sorted(set(sales[0]) | set(sales[1])):
        side = 0 if d in sales[0] else 1
        sale = sales[side][d]
        record = {field: sale[field] for field in ("decision", "symbol", "entry")}
        if d in common:
            left, right = sales[0][d], sales[1][d]
            if any(left[field] != right[field] for field in ("decision", "symbol", "entry")):
                raise ValueError("Common nomination has incompatible entry")
            delta = nets[0][d] - nets[1][d]
            size = D(left["units"]) != D(right["units"])
            timing = left["exit"] != right["exit"]
            reason = left["reason"] != right["reason"]
            if not (size or timing or reason):
                same_delta += delta
            else:
                changed_delta += delta
                changed.append(dict(record, kucoin=_terms(left), binance=_terms(right),
                                    size_changed=size, exit_changed=timing,
                                    reason_changed=reason, delta=_money(delta)))
            continue
        other = 1 - side
        only_n[side] += 1
        only_net[side] += nets[side][d]
        status = reviews[other][d]["status"]
        blocker = None
        if status == "busy":
            pos = bisect_left(times[other], d) - 1
            if pos < 0:
                raise ValueError("Missing blocking purchase")
            prior = times[other][pos]
            held = sales[other][prior]
            if not held["entry"] <= d <= held["exit"]:
                raise ValueError("Busy status not supported by sale")
            blocker = {f: held[f] for f in ("decision", "symbol", "entry", "exit", "reason")}
            if prior in common:
                if sales[side][prior]["exit"] >= d:
                    raise ValueError("Opposite sale had not yet freed the slot")
                roots[d] = (prior, "different_exit")
            else:
                roots[d] = roots[prior]
        elif status in ("close", "open"):
            roots[d] = (d, status)
        else:
            raise ValueError("Unexpected unilateral purchase status " + status)
        exclusive.append(dict(record, purchased_on=names[side], terms=_terms(sale),
                              other_status=status, blocker=blocker, root=roots[d][0], cause=roots[d][1]))
    delta = same_delta + changed_delta + only_net[0] - only_net[1]
    if delta != D(k["cash"]) - D(b["cash"]):
        raise ValueError("Execution difference failed to reconcile")
    return dict(matched=len(common), identical_terms=len(common)-len(changed), changed_terms=len(changed),
                k_only=only_n[0], b_only=only_n[1], same_delta=_money(same_delta),
                changed_delta=_money(changed_delta), k_only_net=_money(only_net[0]),
                b_only_net=_money(only_net[1]), delta=_money(delta), changed=changed, exclusive=exclusive)


def analyze(cases):
    with localcontext() as ctx:
        ctx.prec = 60
        keys = sorted({(window, signal, fee) for window, signal, _, fee in cases})
        return {"|".join((w, s, f)): _panel(cases[w, s, "kucoin", f], cases[w, s, "binance", f])
                for w, s, f in keys}
