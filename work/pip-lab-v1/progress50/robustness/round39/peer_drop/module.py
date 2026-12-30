"""Leave out unshared purchases by coin or UTC decision month, without refills."""
from decimal import Decimal as D, localcontext


_FIELDS = ("wait", "gross1", "net24")
_SIGNS = {"binance": 1, "kucoin": -1}


def _contribution(row):
    feed = row["signal"]
    if feed not in _SIGNS or row["execution"] != feed or row["pair"] not in ("shared", "unshared"):
        raise ValueError("Invalid feed or pair status")
    decision = row["decision"]
    if not row["symbol"] or not decision.endswith("Z") or decision[4:5] != "-":
        raise ValueError("Missing symbol or UTC decision")
    units, close, opening = (D(row[k]) for k in ("units", "c1", "o1"))
    gross = D(row["marks"][1]["gross"])
    net = D(row["marks"][24]["net"])
    if not all(v.is_finite() for v in (units, close, opening, gross, net)):
        raise ValueError("Nonfinite contribution")
    if min(units, close, opening) <= 0 or net != D(row["net"]):
        raise ValueError("Invalid timing inputs or final net mismatch")
    signed = tuple(_SIGNS[feed] * v for v in (units * (opening - close), gross, net))
    return feed, row["pair"] == "unshared", row["symbol"], decision[:7], signed


def _result(records, dimension=None, label=None):
    whole, unshared, change = ([D(0)] * 3 for _ in range(3))
    removed = dict.fromkeys(_SIGNS, 0)
    for record in records:
        feed, is_unshared, _, _, values = record
        if is_unshared and dimension is not None and record[dimension] == label:
            removed[feed] += 1
            for i, value in enumerate(values):
                change[i] -= value
            continue
        for i, value in enumerate(values):
            whole[i] += value
            if is_unshared:
                unshared[i] += value

    def amounts(numbers):
        return {field: format(value, "f") if value else "0" for field, value in zip(_FIELDS, numbers)}

    return {"whole": amounts(whole), "unshared": amounts(unshared),
            "change": amounts(change), "removed": removed}


def analyze(rows):
    with localcontext() as context:
        context.prec = 60
        groups, seen = {}, set()
        for row in rows:
            key = row["micro"], row["signal"], row["decision"]
            if key in seen:
                raise ValueError("Repeated sale for one feed, charge and decision")
            seen.add(key)
            groups.setdefault(row["micro"], []).append(_contribution(row))
        result = {}
        for micro, records in sorted(groups.items()):
            base = _result(records)
            item = {"baseline": base}
            for name, dimension in (("by_coin", 2), ("by_month", 3)):
                item[name] = {}
                for label in sorted({r[dimension] for r in records if r[1]}):
                    reduced = _result(records, dimension, label)
                    for gap in ("whole", "unshared"):
                        for field in _FIELDS:
                            if D(reduced[gap][field]) - D(base[gap][field]) != D(reduced["change"][field]):
                                raise ValueError("Exclusion did not reconcile")
                    item[name][label] = reduced
            result[micro] = item
        return result
