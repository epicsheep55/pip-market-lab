"""Static attribution on decisions funded by both archived controls."""
from datetime import datetime, timedelta
from decimal import Decimal as D, InvalidOperation, localcontext


def _number(value):
    try:
        amount = D(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid or missing amount") from exc
    if not amount.is_finite():
        raise ValueError("Nonfinite amount")
    return amount


def _dollars(value):
    return format(value, "f") if value else "0"


def _index(key, lag, leg):
    expected = dict(zip(("window", "feed", "micro"), key, strict=True))
    sales = {}
    for row in leg["sales"]:
        if any(row.get(k, v) != v for k, v in expected.items()):
            raise ValueError("Mismatched control")
        d, symbol = row["decision"], row["symbol"]
        if not symbol or d in sales or not d.endswith(":00Z") or not row["entry"].endswith(":00Z"):
            raise ValueError("Invalid or repeated decision")
        decision = datetime.fromisoformat(d)
        if decision.hour % 6 or datetime.fromisoformat(row["entry"]) != decision + timedelta(hours=lag):
            raise ValueError("Wrong decision or entry hour")
        debit, credit, net, cap = (_number(row[k]) for k in ("debit", "credit", "net", "cap"))
        if not 0 < debit <= cap <= D(".62") or credit < 0 or credit - debit != net:
            raise ValueError("Control settlement mismatch")
        sales[d] = symbol, cap, net, decision.day % 2
    account = leg["account"]
    if (int(account["missing"]) or int(account["unresolved"]) or int(account["sales"]) != len(sales)
            or D(8) + sum(r[2] for r in sales.values()) != _number(account["cash"])):
        raise ValueError("Incomplete or inconsistent control account")
    return sales


def _compare(key, controls):
    a, b = (_index(key, lag, controls[lag]) for lag in (1, 2))
    shared = a.keys() & b.keys()
    odd = even = lower = upper = D(0)
    for d in sorted(shared):
        if a[d][:2] != b[d][:2]:
            raise ValueError("Decision has different nominee or cap")
        shift = b[d][2] - a[d][2]
        if a[d][3]:
            odd += shift
        else:
            even += shift
        lower += min(D(0), shift)
        upper += max(D(0), shift)
    common = sum((b[d][2] for d in shared), D(0)) - sum((a[d][2] for d in shared), D(0))
    only_a, only_b = a.keys() - shared, b.keys() - shared
    complete = _number(controls[2]["account"]["cash"]) - _number(controls[1]["account"]["cash"])
    if (odd + even != common or lower + upper != common
            or complete != common + sum(b[d][2] for d in only_b) - sum(a[d][2] for d in only_a)):
        raise ValueError("Paired and unpaired contributions failed to reconcile")
    return dict(shared=len(shared), one_only=len(only_a), two_only=len(only_b),
                odd_delta=_dollars(odd), even_delta=_dollars(even),
                min_delta=_dollars(lower), max_delta=_dollars(upper), common_delta=_dollars(common))


def analyze(cases):
    with localcontext() as ctx:
        ctx.prec = 64
        return {"|".join(k): _compare(k, controls) for k, controls in sorted(cases.items())}
