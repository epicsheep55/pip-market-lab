"""Attribute changes at the same funded decision against the one-hour control."""
from bisect import bisect_left
from collections import Counter
from decimal import Decimal as D, localcontext


def _amount(sale):
    value = D(sale["credit"]) - D(sale["debit"])
    if not value.is_finite() or value != D(sale["net"]):
        raise ValueError("Invalid net at " + sale["decision"])
    return value


def _money(value):
    return format(value, "f") if value else "0"


def _index(rows, halt):
    out = {}
    for row in rows:
        t = row["decision"]
        if halt and t >= halt:
            continue
        if t in out:
            raise ValueError("Duplicate decision")
        out[t] = row
    return out


def _compare(legs, mixed):
    halt = mixed["halt"]
    books = (legs[1], mixed)
    reviews = [_index(book["reviews"], halt) for book in books]
    sales = [_index(book["sales"], halt) for book in books]
    delayed = _index(legs[2]["sales"], halt)
    if reviews[0].keys() != reviews[1].keys():
        raise ValueError("Unmatched supported review prefix")
    names = ("one", "mix")
    times = [sorted(book) for book in sales]
    nets = [{t: _amount(s) for t, s in book.items()} for book in sales]
    for i in (0, 1):
        if set(sales[i]) != {t for t, row in reviews[i].items() if row["status"] == "bought"}:
            raise ValueError("Purchase and review membership differ")
        if any(s["symbol"] != reviews[i][t]["symbol"] for t, s in sales[i].items()):
            raise ValueError("Purchased asset differs from nominee")
    shared = set(sales[0]) & set(sales[1])
    lost = set(sales[0]) - shared
    added = set(sales[1]) - shared
    changed = lost | added
    roots, details = {}, []
    busy = status_changes = 0
    for t in sorted(reviews[0]):
        a, b = reviews[0][t], reviews[1][t]
        if a["symbol"] != b["symbol"]:
            raise ValueError("Mixed nomination differs from control")
        busy += (a["status"] == "busy") != (b["status"] == "busy")
        status_changes += a["status"] != b["status"]
        if t not in changed:
            continue
        blocked = 1 if t in lost else 0
        reason = reviews[blocked][t]["status"]
        link = ""
        if reason == "busy":
            pos = bisect_left(times[blocked], t) - 1
            if pos < 0:
                raise ValueError("Busy without prior purchase")
            link = times[blocked][pos]
            previous = sales[blocked][link]
            if not previous["entry"] <= t <= previous["exit"]:
                raise ValueError("Earlier lot cannot explain occupancy")
            if link in shared:
                opposing = sales[1 - blocked][link]
                if opposing["exit"] >= t:
                    raise ValueError("Opposing account also occupied")
                cause = "stop_timing" if "stop" in (previous["reason"], opposing["reason"]) else "exit_timing"
                root = (link, cause)
            else:
                root = roots[link]
        else:
            if reason not in ("close", "open", "late"):
                raise ValueError("Unexplained refusal " + reason)
            root = (t, reason)
        roots[t] = root
        details.append(dict(decision=t, blocked=names[blocked], reason=reason, blocker=link,
                            root=root[0], cause=root[1]))
    shared_delta = sum((nets[1][t] - nets[0][t] for t in shared), D(0))
    lost_delta = -sum((nets[0][t] for t in lost), D(0))
    added_delta = sum((nets[1][t] for t in added), D(0))
    total = shared_delta + lost_delta + added_delta
    if total != sum(nets[1].values()) - sum(nets[0].values()):
        raise ValueError("Unreconciled purchase attribution")
    if not halt and D(mixed["cash"]) - D(legs[1]["account"]["cash"]) != total:
        raise ValueError("Unreconciled cash difference")
    return dict(shared=len(shared), lost=len(lost), added=len(added), busy_changed=busy,
                shared_delta=_money(shared_delta), lost_delta=_money(lost_delta),
                added_delta=_money(added_delta), total_delta=_money(total),
                halt=halt, prefix_only=bool(halt), compared_reviews=len(reviews[0]),
                status_changes=status_changes, absent_both=len(added - delayed.keys()),
                lost_also_bought_delayed=len(lost & delayed.keys()),
                causes=dict(Counter(r[1] for r in roots.values())), changes=details)


def analyze(cases, paths):
    with localcontext() as ctx:
        ctx.prec = 60
        return {"|".join((*key, policy)): _compare(legs, paths[(*key, policy)])
                for key, legs in cases.items() for policy in ("odd", "even")}
