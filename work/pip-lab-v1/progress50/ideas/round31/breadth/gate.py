"""PIP-343. One isolated feed and start. No cash account or price lookup."""
from collections import deque
from decimal import Decimal, localcontext

SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
MICROS = (0, 200)


def appointment(offers, d, s, fee):
    row = offers.get((d, s, fee))
    if not isinstance(row, dict) or row.get("status") not in ("ok", "close", "open"):
        raise ValueError("Required observation missing or invalid")
    if row["status"] == "ok":
        t = row.get("exit")
        if type(t) is not int or not d + 1 <= t <= d + 25 or "net" not in row:
            raise ValueError("Incomplete or mistimed sale")
    return row


def evaluate(reviews, offers, end):
    """Return decisions and named-review evidence. All times in UTC hours."""
    if type(end) is not int:
        raise ValueError("Invalid end")
    settled = {s: deque() for s in SYMS}
    pending = {}
    choices, ledger = {}, []
    previous = None
    with localcontext() as ctx:
        ctx.prec = 80
        for d, s in reviews:
            if (type(d) is not int or d % 6 or d >= end or
                    (previous is not None and d <= previous) or s not in ("", *SYMS)):
                raise ValueError("Invalid nomination clock or symbol")
            previous = d
            for coin in SYMS:
                history = settled[coin]
                if coin in pending and pending[coin][0] < d:
                    hour, pair = pending.pop(coin)
                    vals = tuple(arm["net"] for arm in pair)
                    if not all(isinstance(n, Decimal) and n.is_finite() for n in vals):
                        raise ValueError("Invalid settled value")
                    history.append((hour, *vals))
                while history and history[0][0] < d - 672:
                    history.popleft()
            choices[d] = ""
            if not s:
                continue
            history = settled[s]
            base = sum((item[1] for item in history), Decimal(0))
            extra = sum((item[2] for item in history), Decimal(0))
            keep = int(bool(history) and base > 0 and extra > 0)
            if keep:
                choices[d] = s
            # Only after fixing the choice do we look up this appointment.
            if s in pending:
                observe = "busy"
            elif d + 25 >= end:
                observe = "late"
            else:
                pair = tuple(appointment(offers, d, s, fee) for fee in MICROS)
                if all(arm["status"] == "ok" for arm in pair):
                    pending[s] = (max(arm["exit"] for arm in pair), pair)
                    observe = "paired"
                else:
                    observe = "refused"
            ledger.append((d, s, len(history), base, extra, keep, observe))
    return choices, ledger
