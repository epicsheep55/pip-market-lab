"""Transfer already selected intervals across feeds without changing their dates."""
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext


def _money(value):
    return format(value, "f") if value else "0"


def _stamp(text):
    stamp = datetime.fromisoformat(text)
    if stamp.minute or stamp.strftime("%Y-%m-%dT%H:00Z") != text:
        raise ValueError("Nonhourly UTC boundary")
    return stamp


def _book(case):
    trades = {}
    for sale in case["sales"]:
        identity = sale["symbol"], sale["entry"], sale["exit"]
        if identity in trades or not identity[0] or _stamp(identity[1]) > _stamp(identity[2]):
            raise ValueError("Repeated or invalid settlement")
        value = D(sale["credit"]) - D(sale["debit"])
        if not value.is_finite() or value != D(sale["net"]):
            raise ValueError("Invalid settlement net")
        trades[identity] = value
    cash = D(case["cash"])
    if D(8) + sum(trades.values()) != cash:
        raise ValueError("Recorded closing cash does not reconcile")
    return trades, cash


def _summarize(book, start, end):
    trades, cash = book
    selected = {identity for identity in trades if start <= identity[2] < end}
    net = sum((trades[identity] for identity in selected), D(0))
    # The signed interval remains visible, but a losing interval cannot boost cash.
    left = cash - max(D(0), net)
    return selected, dict(count=len(selected), net=_money(net), cash_after=_money(left), above_8=left > 8)


def _matches(left, right):
    keys = sorted(left & right, key=lambda x: (x[2], x[1], x[0]))
    return dict(shared_settlements=len(keys),
                shared_ids=[dict(symbol=s, entry=a, exit=b) for s, a, b in keys])


def _compare(cases, best, hold, window, micro):
    keys = [(hold, window, feed, micro) for feed in ("kucoin", "binance")]
    books = [_book(cases[key]) for key in keys]
    first = _stamp({"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}[window])
    last = _stamp("2026-12-01T00:00Z")
    own_ids, ranges, result = [], [], {}
    for index, key in enumerate(keys):
        fixed = best[key]
        start, end = fixed["start"], fixed["end"]
        lo, hi = _stamp(start), _stamp(end)
        if not first <= lo < hi <= last or hi - lo != timedelta(hours=168):
            raise ValueError("Selected interval is not a fully observed seven days")
        ranges.append((lo, hi))
        ids, own = _summarize(books[index], start, end)
        opposing, other = _summarize(books[1-index], start, end)
        if D(fixed["net"]) != D(own["net"]) or int(fixed["count"]) != own["count"]:
            raise ValueError("Selected interval differs from supplied evidence")
        own_ids.append(ids)
        result[key[2] + "_interval"] = dict(start=start, end=end, own=own, other=other,
                                           **_matches(ids, opposing))
    overlap = min(hi for _, hi in ranges) - max(lo for lo, _ in ranges)
    result["overlap_hours"] = max(0, overlap // timedelta(hours=1))
    result.update(_matches(*own_ids))
    return result


def analyze(cases, best):
    if cases.keys() != best.keys():
        raise ValueError("Case and fixed interval coverage differ")
    with localcontext() as context:
        context.prec = 60
        keys = sorted({(h, w, m) for h, w, _, m in cases})
        return {"|".join(key): _compare(cases, best, *key) for key in keys}
