"""Check recorded daily costs once, then fund schedules in exact trillionths."""
from bisect import bisect_right
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation


SCALE = 10**12
FLOOR = 42 * SCALE // 100
CAP = 62 * SCALE // 100
MIN_NET = 10 * CAP - 8 * SCALE
HOUR = timedelta(hours=1)


def _scaled(text):
    try:
        value = Decimal(text)
        if not value.is_finite() or abs(value.as_tuple().exponent) > 40:
            raise ValueError("Expected a finite recorded amount")
        numerator, denominator = value.as_integer_ratio()
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("Malformed recorded amount") from exc
    amount, remainder = divmod(numerator * SCALE, denominator)
    if remainder:
        raise ValueError("Amount does not fit trillionths")
    return amount


def _utc(text):
    if not isinstance(text, str) or len(text) != 17 or not text.endswith(":00Z"):
        raise ValueError("Expected a UTC hour")
    return datetime.fromisoformat(text)


def build(rows):
    """Accept one sorted eligible case. Invalid evidence raises ValueError."""
    starts, exits, nets = [], [], []
    key = None
    for row in rows:
        case = row.get("feed"), row.get("micro")
        if (case[0] not in ("kucoin", "binance") or case[1] not in ("0", "200")
                or (key is not None and case != key)):
            raise ValueError("Unknown or mixed account terms")
        key = case
        if row.get("status") != "ok" or not row.get("symbol"):
            raise ValueError("Incomplete eligible sale")
        d, e, x = (_utc(row.get(k)) for k in ("decision", "entry", "exit"))
        if (starts and d <= starts[-1]) or d.hour % 6 or e != d + HOUR:
            raise ValueError("Unsorted, duplicate or invalid purchase")
        if not ((row.get("reason") == "time" and x == e + 24 * HOUR)
                or (row.get("reason") == "stop" and e <= x < e + 24 * HOUR)):
            raise ValueError("Invalid daily sale")
        q, buy, sell, debit, credit, net, gross = (
            _scaled(row.get(k)) for k in ("units", "buy", "sell", "debit", "credit", "net", "gross"))
        extra = int(case[1]) * (SCALE // 1_000_000)
        if min(q, buy, sell, credit) <= 0 or not FLOOR * SCALE <= q * buy < debit * SCALE <= CAP * SCALE:
            raise ValueError("Invalid quantity, price, principal or debit")
        if ((debit - extra) * SCALE * 1000 != q * buy * 1001
                or (credit + extra) * SCALE * 1000 != q * sell * 999
                or net != credit - debit or gross < net):
            raise ValueError("Recorded charge or net mismatch")
        starts.append(d)
        exits.append(x)
        nets.append(net)

    # First allowable decision is strictly after the previous sale hour.
    following = tuple(bisect_right(starts, x) for x in exits)
    gains = tuple(nets)
    n, cutoff = len(gains), MIN_NET

    def evaluate(path):
        if not isinstance(path, tuple):
            raise ValueError("Expected a tuple of row indices")
        total = first = 0
        funded = True
        for i in path:
            if type(i) is not int or not first <= i < n:
                raise ValueError("Invalid, repeated, unsorted or occupied decision")
            if total < cutoff:
                funded = False
            total += gains[i]
            first = following[i]
        return total if funded else None

    return evaluate
