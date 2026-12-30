"""Independent best-sale and best-month omissions on four-month exit cohorts."""
from datetime import datetime
from decimal import Decimal as D, InvalidOperation, localcontext


MONTHS = tuple(f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)
               if (2025, 8) <= (y, m) <= (2026, 11))


def _value(row, field):
    try:
        result = D(row[field])
    except (KeyError, TypeError, InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid or missing " + field) from exc
    if not result.is_finite():
        raise ValueError("Nonfinite " + field)
    return result


def _money(n):
    return format(n, "f") if n else "0"


def _window(months, grouped):
    rows = [sale for m in months for sale in grouped[m]]
    totals = {m: sum((r[2] for r in grouped[m]), D(0)) for m in months}
    # Original sorted order breaks all positive ties by the earliest UTC label.
    sale, symbol, gain = max((r for r in rows if r[2] > 0),
                             key=lambda r: r[2], default=("", "", D(0)))
    month = max((m for m in months if totals[m] > 0), key=totals.get, default="")
    month_net = totals.get(month, D(0))
    less_sale = sum((x for t, _, x in rows if t != sale), D(0))
    less_month = sum((x for t, _, x in rows if t[:7] != month), D(0))
    if less_sale + gain != sum(totals.values()) or less_month + month_net != sum(totals.values()):
        raise ValueError("Independent residuals disagree")
    return dict(sale=sale, symbol=symbol, month=month, sale_net=_money(gain),
                month_net=_money(month_net), less_sale=_money(less_sale), less_month=_money(less_month))


def analyze(cases):
    result = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for (feed, micro), rows in sorted(cases.items()):
            if feed not in ("kucoin", "binance") or micro not in ("0", "200"):
                raise ValueError("Unexpected case")
            grouped = {m: [] for m in MONTHS}
            seen = set()
            for r in rows:
                expected = dict(feed=feed, micro=micro, window="full")
                if any(r.get(k, v) != v for k, v in expected.items()):
                    raise ValueError("Mismatched case")
                t, symbol = r.get("exit"), r.get("symbol")
                if (not isinstance(t, str) or len(t) != 17 or not t.endswith(":00Z")
                        or t[:7] not in grouped or not symbol or t in seen):
                    raise ValueError("Invalid settlement or duplicate exit")
                datetime.fromisoformat(t)
                seen.add(t)
                debit, credit, net = (_value(r, k) for k in ("debit", "credit", "net"))
                if debit <= 0 or credit < 0 or credit - debit != net:
                    raise ValueError("Unreconciled sale")
                grouped[t[:7]].append((t, symbol, net))
            for bucket in grouped.values():
                bucket.sort()
            result[f"{feed}|{micro}"] = {m: _window(MONTHS[i:i+4], grouped)
                                         for i, m in enumerate(MONTHS[:-3])}
    return result
