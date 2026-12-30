"""Compare fixed nomination clocks across charges. Never replay or resize a lot."""
from decimal import Decimal as D, Inexact, localcontext
from itertools import product


_WINDOWS = ("full", "restart")
_FEEDS = ("kucoin", "binance")
_FEES = (0, 200, 600, 30_000)
_PAIRS = ((0, 200), (0, 600), (200, 600), (0, 30_000), (200, 30_000))
_STATUSES = ("blank", "busy", "late", "close", "open", "bought")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _index(reviews, sales):
    clocks = {k: {} for k in product(_WINDOWS, _FEEDS, _FEES)}
    lots = {k: {} for k in clocks}
    for rows, groups in ((reviews, clocks), (sales, lots)):
        for row in rows:
            k = row["window"], row["feed"], row["micro"]
            t = row["decision"]
            _require(type(k[2]) is int and k in groups and type(t) is str and t
                     and t not in groups[k], "unexpected case or duplicate clock")
            groups[k][t] = row
    for k, observations in clocks.items():
        _require(observations, "missing review set")
        bought = set()
        for t, row in observations.items():
            status = row["status"]
            _require(status in _STATUSES and type(row["symbol"]) is str
                     and (status == "blank") == (row["symbol"] == ""), "invalid review")
            if status == "bought":
                bought.add(t)
        _require(lots[k].keys() == bought, "purchase without sale or sale without purchase")
        fee = D(k[2]) / 1_000_000
        for t, sale in lots[k].items():
            _require(sale["symbol"] == observations[t]["symbol"]
                     and sale["reason"] in ("stop", "time"), "misaligned sale")
            q, buy, sell, net = (sale[field] for field in ("units", "buy", "sell", "net"))
            _require(all(type(v) is D and v.is_finite() for v in (q, buy, sell, net))
                     and min(q, buy, sell) > 0, "invalid lot terms")
            _require(net == q * (sell * D(".999") - buy * D("1.001")) - 2 * fee,
                     "sale net does not include exactly two fixed charges")
    return clocks, lots


def _comparison(labels, before, after, old, new):
    _require(before.keys() == after.keys(), "review clocks changed")
    shared = old.keys() & new.keys()
    gained, lost = new.keys() - shared, old.keys() - shared
    changes = []
    shifted = resized = 0
    resize_delta = D(0)
    for t in sorted(before):
        a, b = before[t], after[t]
        _require(a["symbol"] == b["symbol"], "nomination changed")
        prev, curr = old.get(t), new.get(t)
        shift = a["status"] != b["status"]
        shifted += shift
        if t in shared:
            _require(all(prev[f] == curr[f] for f in ("entry", "exit", "reason", "buy", "sell")),
                     "retained price, reason or dates changed")
            if prev["units"] == curr["units"]:
                continue
            resized += 1
            resize_delta += (curr["units"] - prev["units"]) * (
                prev["sell"] * D(".999") - prev["buy"] * D("1.001"))
            action = "resized"
        elif shift:
            action = "gained" if t in gained else "lost" if t in lost else "shifted"
        else:
            continue
        detail = dict(**labels, decision=t, symbol=a["symbol"], change=action,
                      status_before=a["status"], status_after=b["status"])
        for suffix, lot in (("before", prev), ("after", curr)):
            for field in ("entry", "exit", "reason", "units", "net"):
                detail[field + "_" + suffix] = "" if lot is None else lot[field]
        changes.append(detail)

    def total(records, dates):
        return sum((records[t]["net"] for t in dates), D(0))

    def stops(records, dates):
        return sum(records[t]["reason"] == "stop" for t in dates)

    shared_delta = total(new, shared) - total(old, shared)
    gained_net, lost_net = total(new, gained), total(old, lost)
    net_before, net_after = total(old, old), total(new, new)
    # Extra cost on retained lots only. Gained/lost lots carry their own full net.
    fixed_delta = -2 * D(labels["micro"] - labels["baseline"]) * len(shared) / 1_000_000
    selection_delta = gained_net - lost_net
    net_delta = net_after - net_before
    _require(shared_delta == fixed_delta + resize_delta
             and shared_delta + selection_delta == net_delta, "unreconciled net difference")
    _require(shifted + resized == len(changes), "unreconciled clock changes")
    summary = dict(**labels, reviews=len(before), sales_before=len(old), sales_after=len(new),
                   retained=len(shared), gained=len(gained), lost=len(lost), resized=resized,
                   shifted=shifted, changed=len(changes), stops_before=stops(old, old),
                   stops_after=stops(new, new), retained_stops=stops(old, shared),
                   gained_stops=stops(new, gained), lost_stops=stops(old, lost),
                   net_before=net_before, net_after=net_after, shared_delta=shared_delta,
                   gained_net=gained_net, lost_net=lost_net, selection_delta=selection_delta,
                   fixed_delta=fixed_delta, resize_delta=resize_delta, net_delta=net_delta)
    return summary, changes


def compare(reviews, sales):
    """Return 20 case pairs and only status or unit changes, in decision order."""
    summaries, changes = [], []
    with localcontext() as ctx:
        ctx.prec = 96
        ctx.traps[Inexact] = True
        clocks, lots = _index(reviews, sales)
        for window, feed, (base, fee) in product(_WINDOWS, _FEEDS, _PAIRS):
            a, b = (window, feed, base), (window, feed, fee)
            labels = dict(window=window, feed=feed, micro=fee, baseline=base)
            summary, dated = _comparison(labels, clocks[a], clocks[b], lots[a], lots[b])
            summaries.append(summary)
            changes.extend(dated)
    return summaries, changes


def tests():
    """Synthetic same-hour stop, resized loss, foregone winner and unfilled gates."""
    reviews, sales = [], []
    for window, feed, micro in product(_WINDOWS, _FEEDS, _FEES):
        high = micro >= 600
        for day, (low_status, high_status) in enumerate((
                ("bought", "bought"), ("bought", "bought"), ("bought", "close"),
                ("open", "bought"), ("open", "close"), ("blank", "blank")), 1):
            if feed == "binance":
                low_status = high_status = "blank"
            status = high_status if high else low_status
            base = dict(window=window, feed=feed, micro=micro,
                        decision=f"2001-01-{day:02d}T00:00Z", symbol="X" if status != "blank" else "")
            reviews.append(dict(**base, status=status))
            if status != "bought":
                continue
            qty = D(".45") if day == 1 and high else D(".5")
            stop = day in (1, 4)
            entry = f"2001-01-{day:02d}T01:00Z"
            price = D(".8") if stop else D("1.1")
            debit = qty * D("1.001") + D(micro) / 1_000_000
            credit = qty * price * D(".999") - D(micro) / 1_000_000
            sales.append(dict(**base, entry=entry, exit=entry if stop else f"2001-01-{day+1:02d}T01:00Z",
                              reason="stop" if stop else "time", units=qty, buy=D(1), sell=price,
                              debit=debit, credit=credit, net=credit-debit))
    summaries, changes = compare(reviews[::-1], sales[::-1])
    main = summaries[1]
    count = 0
    for actual, expected in (
        (len(summaries), 20), (len(changes), 32),
        ((main["baseline"], main["micro"]), (0, 600)),
        ((main["sales_before"], main["sales_after"], main["retained"]), (3, 3, 2)),
        ((main["gained"], main["lost"], main["shifted"], main["resized"]), (1, 1, 3, 1)),
        ((main["stops_before"], main["stops_after"], main["retained_stops"]), (1, 2, 1)),
        ((main["gained_stops"], main["lost_stops"]), (1, 0)),
        (main["fixed_delta"], D("-.0024")), (main["resize_delta"], D(".01009")),
        (main["shared_delta"], D(".00769")), (main["lost_net"], D(".04895")),
        (main["gained_net"], D("-.1021")), (main["net_delta"], D("-.14336")),
        ([r["change"] for r in changes[:4]], ["resized", "lost", "gained", "shifted"]),
        (changes[1]["units_after"], ""), (changes[2]["net_before"], ""),
        ((summaries[0]["changed"], summaries[0]["net_delta"]), (0, D("-.0012"))),
        ((summaries[5]["sales_before"], summaries[5]["net_delta"]), (0, D(0))),
    ):
        if actual != expected:
            raise AssertionError((actual, expected))
        count += 1
    for rr, ss in ((reviews + reviews[:1], sales), (reviews, sales + sales[:1]),
                   (reviews, sales[1:]), (reviews[5:], sales[3:]),
                   (reviews, [dict(sales[0], net=D(0)), *sales[1:]]),
                   (reviews, [dict(sales[0], reason="time"), *sales[1:]]),
                   ([dict(reviews[0], symbol="Y"), *reviews[1:]],
                    [dict(sales[0], symbol="Y"), *sales[1:]])):
        try:
            compare(rr, ss)
        except ValueError:
            count += 1
        else:
            raise AssertionError("accepted a broken comparison")
    return count
