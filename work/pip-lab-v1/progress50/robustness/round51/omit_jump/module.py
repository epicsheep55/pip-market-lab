"""Minimum count of individually profitable sales whose removal erases each gain."""
from decimal import Decimal as D, InvalidOperation, localcontext


def _amount(row, field):
    try:
        x = D(row[field])
    except (InvalidOperation, TypeError, KeyError, ValueError) as exc:
        raise ValueError(f"Missing or invalid {field}") from exc
    if not x.is_finite():
        raise ValueError(f"Nonfinite {field}")
    return x


def _fmt(x):
    return format(x, "f") if x else "0"


def _cut(key, rows):
    wins, seen = [], set()
    net = D(0)
    for row in rows:
        if any(row.get(name, value) != value for name, value in zip(("window", "feed", "micro"), key)):
            raise ValueError("Wrong ledger")
        identity = row.get("entry"), row.get("symbol"), row.get("exit")
        if not all(identity) or identity in seen or identity[0] > identity[2]:
            raise ValueError("Invalid or duplicate sale")
        seen.add(identity)
        debit, credit, amount = (_amount(row, name) for name in ("debit", "credit", "net"))
        if debit <= 0 or credit < 0 or credit - debit != amount:
            raise ValueError("Inconsistent recorded sale")
        net += amount
        if "settled" in row and _amount(row, "settled") != D(8) + net:
            raise ValueError("Original settled cash mismatch")
        if amount > 0:
            wins.append((amount, *identity))
    wins.sort(key=lambda item: (-item[0], *item[1:]))
    before = after = net
    k = 0
    while after > 0:
        before, after = after, after - wins[k][0]
        k += 1
    cutoff = wins[k - 1][0] if k else None
    return dict(k=k, before=_fmt(before), after=_fmt(after),
                tie_n=sum(r[0] == cutoff for r in wins),
                tie_used=sum(r[0] == cutoff for r in wins[:k]),
                entries=[r[1] for r in wins[:k]])


def analyze(cases):
    with localcontext() as ctx:
        ctx.prec = 64
        return {"|".join(key): _cut(key, rows) for key, rows in sorted(cases.items())}
