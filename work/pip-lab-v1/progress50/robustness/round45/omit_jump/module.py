"""Count repeated sale endpoints and recorded terms, without pooling balances."""
from collections import Counter
from decimal import Decimal as D, InvalidOperation, localcontext
from itertools import product


RESTART = ("restart_rows", "restart_endpoints", "restart_exact", "restart_wins",
           "restart_wins_endpoint", "restart_wins_repeated", "restart_wins_exact",
           "restart_flips", "restart_only")
FEES = ("fee_base_rows", "fee_extra_rows", "fee_pairs", "fee_same_terms",
        "fee_both_positive", "fee_both_positive_same_terms", "fee_flips",
        "fee_positive_to_negative", "fee_negative_to_positive", "fee_flips_same_terms",
        "fee_zero_transitions", "fee_win_changes", "fee_base_only", "fee_extra_only")
EXTRA = D("0.0002")


def _money(r, name):
    try:
        x = D(r[name])
    except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid " + name) from exc
    if not x.is_finite():
        raise ValueError("Nonfinite " + name)
    return x


def _index(rows):
    indexed = {}
    seen = set()
    for r in rows:
        key = r.get("symbol"), r.get("entry"), r.get("exit")
        if (not all(key) or key[1] > key[2] or key in indexed or key[1] in seen
                or not r.get("decision") or not r.get("reason")):
            raise ValueError("Invalid or duplicate sale endpoint")
        seen.add(key[1])
        units, buy, sell, gross, debit, credit, net = (
            _money(r, k) for k in ("units", "buy", "sell", "gross", "debit", "credit", "net"))
        if min(units, buy, sell, debit, credit) <= 0 or credit - debit != net:
            raise ValueError("Invalid recorded sale amounts")
        terms = r["decision"], r["reason"], units, buy, sell, gross
        indexed[key] = terms, debit, credit, net
    return indexed


def _restart(full, restart):
    c = dict.fromkeys(RESTART, 0)
    c["restart_rows"] = len(restart)
    for k, row in restart.items():
        win = row[3] > 0
        c["restart_wins"] += win
        if k not in full:
            c["restart_only"] += 1
            continue
        original = full[k]
        c["restart_endpoints"] += 1
        c["restart_exact"] += original == row
        c["restart_wins_endpoint"] += win
        c["restart_wins_repeated"] += win and original[3] > 0
        c["restart_wins_exact"] += win and original == row
        c["restart_flips"] += (row[3] < 0 < original[3]) or (original[3] < 0 < row[3])
    return c


def _fees(base, extra):
    c = dict.fromkeys(FEES, 0)
    c["fee_base_rows"], c["fee_extra_rows"] = len(base), len(extra)
    c["fee_base_only"] = len(base.keys() - extra.keys())
    c["fee_extra_only"] = len(extra.keys() - base.keys())
    for k in base.keys() & extra.keys():
        b, e = base[k], extra[k]
        x, y = b[3], e[3]
        same = b[0] == e[0]
        if same and (e[1] - b[1] != EXTRA or b[2] - e[2] != EXTRA):
            raise ValueError("Recorded charges disagree on otherwise identical terms")
        both = min(x, y) > 0
        flip = x < 0 < y or y < 0 < x
        c["fee_pairs"] += 1
        c["fee_same_terms"] += same
        c["fee_both_positive"] += both
        c["fee_both_positive_same_terms"] += both and same
        c["fee_flips"] += flip
        c["fee_positive_to_negative"] += y < 0 < x
        c["fee_negative_to_positive"] += x < 0 < y
        c["fee_flips_same_terms"] += flip and same
        c["fee_zero_transitions"] += (x == 0) != (y == 0)
        c["fee_win_changes"] += (x > 0) != (y > 0)
    return c


def _split(compare, a, b):
    summary = compare(a, b)
    summary["zec"] = compare({k: v for k, v in a.items() if k[0] == "ZEC"},
                             {k: v for k, v in b.items() if k[0] == "ZEC"})
    return summary


def analyze(cases):
    with localcontext() as context:
        context.prec = 64
        indexed = {k: _index(rows) for k, rows in cases.items()}
        owners = sorted({(rule, feed) for rule, _, feed, _ in cases})
        windows, charges = ("full", "restart"), ("0", "200")
        if not owners or set(indexed) != {(r, w, f, m) for (r, f), w, m in product(owners, windows, charges)}:
            raise ValueError("Incomplete feed, start or charge comparison")
        restarts, fees = {}, {}
        for rule, feed in owners:
            for m in charges:
                key = rule, "restart", feed, m
                restarts["|".join(key)] = _split(_restart, indexed[rule, "full", feed, m], indexed[key])
            for w in windows:
                key = rule, w, feed
                fees["|".join(key)] = _split(_fees, indexed[key + ("0",)], indexed[key + ("200",)])
        total, zec = Counter(), Counter()
        for group in (restarts, fees):
            for counts in group.values():
                total.update({k: v for k, v in counts.items() if k != "zec"})
                zec.update(counts["zec"])
        return dict(total, zec=dict(zec), restart_groups=len(restarts), fee_groups=len(fees),
                    restarts=restarts, fees=fees)
