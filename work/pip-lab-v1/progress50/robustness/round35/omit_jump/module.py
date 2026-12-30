"""Single-decision sensitivity on fixed, recorded sale marks."""
from decimal import Decimal as D, InvalidOperation, localcontext


HOURS = (1, 4, 12, 24)


def _money(value):
    try:
        number = D(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid dollar value") from exc
    if not number.is_finite():
        raise ValueError("Nonfinite dollar value")
    return number


def _dollars(amount):
    return format(amount, "f") if amount else "0"


def _sign(amount):
    return int(amount > 0) - int(amount < 0)


def _cohort(values):
    # Sort order breaks ties at the earliest decision. Omit at most one per test.
    best = worst = None
    total = D(0)
    for item in values:
        net = item[2]
        total += net
        if net > 0 and (best is None or net > best[2]):
            best = item
        if net < 0 and (worst is None or net < worst[2]):
            worst = item

    out = dict(count=len(values), net=_dollars(total), sign=_sign(total))
    for name, extreme in (("best", best), ("worst", worst)):
        after = total
        out[name] = None
        if extreme is not None:
            decision, symbol, amount = extreme
            after -= amount
            out[name] = dict(decision=decision, symbol=symbol, net=_dollars(amount))
        out["no_" + name] = _dollars(after)
        out["sign_no_" + name] = _sign(after)
        out[name + "_changes_sign"] = _sign(total) != _sign(after)
    return out


def analyze(cases):
    out = {}
    with localcontext() as ctx:
        ctx.prec = 50
        for key, rows in sorted(cases.items()):
            window, feed, micro = key
            expected = dict(window=window, signal=feed, execution=feed, mode="daily", micro=micro)
            seen = set()
            samples = {h: [] for h in HOURS}
            for row in rows:
                decision, symbol = row.get("decision"), row.get("symbol")
                if not decision or decision in seen or not symbol:
                    raise ValueError("Missing asset or duplicate decision")
                seen.add(decision)
                if any(row.get(k, v) != v for k, v in expected.items()):
                    raise ValueError("Mismatched account")
                marks = row.get("marks")
                if not isinstance(marks, dict) or set(marks) != set(HOURS):
                    raise ValueError("Missing or unexpected mark")
                debit = _money(row.get("debit"))
                for h in HOURS:
                    mark = marks[h]
                    if (not isinstance(mark, dict) or not mark.get("exit")
                            or mark.get("reason") not in ("time", "stop")):
                        raise ValueError("Missing sale outcome")
                    sell, credit, net, gross = (_money(mark.get(k)) for k in ("sell", "credit", "net", "gross"))
                    if min(debit, sell, credit) <= 0 or credit - debit != net or gross < net:
                        raise ValueError("Inconsistent recorded mark")
                    if h == 24 and net != _money(row.get("net")):
                        raise ValueError("Disagreement at the daily endpoint")
                    samples[h].append((decision, symbol, net))
            case = out["|".join(key)] = {}
            for h, values in samples.items():
                values.sort()
                case[str(h)] = {
                    "all": _cohort(values),
                    "zec": _cohort([v for v in values if v[1] == "ZEC"]),
                    "other": _cohort([v for v in values if v[1] != "ZEC"]),
                }
    return out
