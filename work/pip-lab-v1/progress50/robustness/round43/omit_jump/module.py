"""Challenge strongest-positive-sale and strongest-positive-month omissions separately."""
from datetime import datetime, timezone
from decimal import Decimal as D, InvalidOperation, localcontext


START = D("8")
END = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _value(row, field):
    try:
        value = D(row[field])
    except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Missing or invalid {field}") from exc
    if not value.is_finite():
        raise ValueError(f"Nonfinite {field}")
    return value


def _money(value):
    return format(value, "f") if value else "0"


def _account(window, rows):
    if window not in ("full", "restart"):
        raise ValueError("Unknown account window")
    year = 2025 if window == "full" else 2026
    start = datetime(year, 8, 1, tzinfo=timezone.utc)
    months = {f"{y}-{m:02d}": D(0) for y in range(year, 2027) for m in range(1, 13)
              if start <= datetime(y, m, 1, tzinfo=timezone.utc) < END}
    cash = START
    previous = None
    sales = []
    for row in rows:
        stamp = row.get("exit")
        if not isinstance(stamp, str) or len(stamp) != 17 or not stamp.endswith(":00Z"):
            raise ValueError("Expected a UTC settlement hour")
        exit_at = datetime.fromisoformat(stamp)
        if not start <= exit_at < END or (previous is not None and exit_at <= previous):
            raise ValueError("Duplicated, unordered or out-of-window settlement")
        previous = exit_at
        debit, credit, recorded, settled = (_value(row, k) for k in ("debit", "credit", "net", "settled"))
        gain = credit - debit
        cash += gain
        if debit <= 0 or credit < 0 or recorded != gain or settled != cash:
            raise ValueError("Inconsistent net or settled cash")
        month = stamp[:7]
        months[month] += gain
        sales.append((month, gain))

    # Ledger order and calendar order give the earliest UTC tie in each maximum.
    best_index = max((i for i, (_, x) in enumerate(sales) if x > 0),
                     key=lambda i: sales[i][1], default=None)
    sale_month, best_sale = sales[best_index] if best_index is not None else ("", D(0))
    best_month = max((m for m, value in months.items() if value > 0),
                     key=months.get, default="")
    month_net = months.get(best_month, D(0))
    # Rebuild from the original sales twice, never deleting both together.
    sale_cash = START + sum(x for i, (_, x) in enumerate(sales) if i != best_index)
    month_cash = START + sum(x for m, x in sales if m != best_month)
    if (cash != START + sum(months.values()) or sale_cash != cash - best_sale
            or month_cash != cash - month_net):
        raise ValueError("Separate omissions do not reconcile")
    sale_wins, month_wins = sale_cash > START, month_cash > START
    direction = "sale_only" if sale_wins and not month_wins else (
        "month_only" if month_wins and not sale_wins else "unchanged")
    return dict(best_sale=_money(best_sale), sale_month=sale_month,
                best_month=best_month, best_month_net=_money(month_net),
                sale_remaining=_money(sale_cash), month_remaining=_money(month_cash),
                sale_survives=sale_wins, month_survives=month_wins,
                same_month=bool(sale_month) and sale_month == best_month,
                changed=sale_wins != month_wins, direction=direction)


def analyze(cases):
    """Accept the parent's validated coverage. A verified empty ledger retains $8."""
    with localcontext() as ctx:
        ctx.prec = 64
        return {"|".join(key): _account(key[1], rows) for key, rows in sorted(cases.items())}
