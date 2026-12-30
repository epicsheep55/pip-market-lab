"""Recorded KK minus BB contributions and same-path restart repeats."""
from collections import defaultdict
from decimal import Decimal as D, InvalidOperation, localcontext
from itertools import product


FEEDS = ("kucoin", "binance")
AMOUNTS = ("units", "buy", "sell", "gross", "debit", "credit", "net", "cap")


def _amount(x):
    try:
        n = D(x)
    except (TypeError, InvalidOperation, ValueError) as exc:
        raise ValueError("Missing or malformed dollars") from exc
    if not n.is_finite():
        raise ValueError("Nonfinite amount")
    return n


def _text(n):
    return format(n, "f") if n else "0"


def _index(case):
    records, seen = {}, set()
    cash = D(8)
    for r in case["sales"]:
        key = r.get("decision"), r.get("symbol"), r.get("entry")
        if (not all(key) or key[0] in seen or not r.get("exit") or not key[0] < key[2] <= r["exit"]
                or r.get("reason") not in ("time", "stop")):
            raise ValueError("Incomplete or duplicate purchase")
        seen.add(key[0])
        amounts = tuple(_amount(r.get(k)) for k in AMOUNTS)
        units, buy, sell, gross, debit, credit, net, cap = amounts
        cash += net
        if (min(units, buy, sell, debit, credit) <= 0 or debit > cap or credit - debit != net
                or _amount(r.get("settled")) != cash):
            raise ValueError("Inconsistent recorded settlement")
        # Same terms may leave different running balances at the two starts.
        records[key] = (r["exit"], r["reason"], *amounts)
    if cash != _amount(case.get("cash")):
        raise ValueError("Original balance mismatch")
    return records, cash


def _net(record):
    return record[-2] if record is not None else D(0)


def _compare(kk, bb, restart):
    left, right = kk[0], bb[0]
    coins = sorted({key[1] for key in left.keys() | right.keys()})
    matched = dict.fromkeys(coins, D(0))
    unmatched = dict.fromkeys(coins, D(0))
    unilateral = {"kk_only": D(0), "bb_only": D(0)}
    stops, ranked = defaultdict(D), []
    for key in sorted(left.keys() | right.keys()):
        d, symbol, entry = key
        a, b = left.get(key), right.get(key)
        diff = _net(a) - _net(b)
        category = "matched" if a and b else "kk_only" if a else "bb_only"
        if category == "matched":
            matched[symbol] += diff
        else:
            unmatched[symbol] += diff
            unilateral[category] += diff
        # Count stopped-sale terms separately. This overlaps the pair attribution.
        stops[symbol] += (_net(a) if a and a[1] == "stop" else D(0)) - (
            _net(b) if b and b[1] == "stop" else D(0))
        ranked.append(dict(decision=d, symbol=symbol, entry=entry, category=category,
                           kk_exit=a[0] if a else "", bb_exit=b[0] if b else "",
                           kk_reason=a[1] if a else "", bb_reason=b[1] if b else "",
                           kk_net=_text(_net(a)) if a else None, bb_net=_text(_net(b)) if b else None,
                           delta=_text(diff)))
    ranked.sort(key=lambda x: (-abs(D(x["delta"])), x["decision"], x["symbol"], x["entry"]))
    by_coin = {s: matched[s] + unmatched[s] for s in coins}
    delta = kk[1] - bb[1]
    if (sum(by_coin.values()) != delta or sum(unilateral.values()) != sum(unmatched.values())
            or sum(D(x["delta"]) for x in ranked) != delta):
        raise ValueError("Attribution does not reconcile to recorded balances")
    return dict(delta=_text(delta), by_coin={s: _text(by_coin[s]) for s in coins},
                matched_by_coin={s: _text(matched[s]) for s in coins},
                unmatched_by_coin={s: _text(unmatched[s]) for s in coins},
                stop_by_coin={s: _text(stops[s]) for s in coins}, stop_delta=_text(sum(stops.values())),
                matched=len(left.keys() & right.keys()), kk_only=len(left.keys() - right.keys()),
                bb_only=len(right.keys() - left.keys()), matched_delta=_text(sum(matched.values())),
                unmatched_delta=_text(sum(unmatched.values())),
                kk_only_delta=_text(unilateral["kk_only"]), bb_only_delta=_text(unilateral["bb_only"]),
                ranked=ranked if restart else ranked[:5])


def _repeats(full, restart):
    # Restrict direct comparisons to decisions in the common calendar.
    common = {k: v for k, v in full.items() if k[0] >= "2026-08-01T00:00Z"}
    paired = common.keys() & restart.keys()
    exact = sum(common[k] == restart[k] for k in paired)
    changed = len(restart) - exact
    return dict(sales=len(restart), exact=exact, changed=changed, matched=len(paired),
                changed_terms=len(paired) - exact, restart_only=len(restart.keys() - common.keys()),
                full_only=len(common.keys() - restart.keys()),
                different_exit=sum(common[k][0:2] != restart[k][0:2] for k in paired),
                different_units=sum(common[k][2] != restart[k][2] for k in paired),
                different_cap=sum(common[k][-1] != restart[k][-1] for k in paired))


def analyze(cases):
    with localcontext() as ctx:
        ctx.prec = 64
        windows = ("full", "restart")
        micros = sorted({k[3] for k in cases})
        if (not micros or not set(micros) <= {"0", "200"} or
                set(cases) != set(product(windows, FEEDS, FEEDS, micros))):
            raise ValueError("Incomplete source pairing")
        index = {k: _index(case) for k, case in cases.items()}
        diagonal, repeats = {}, {}
        for w, m in product(windows, micros):
            a, b = (index[w, f, f, m] for f in FEEDS)
            diagonal[f"{w}|{m}"] = _compare(a, b, w == "restart")
        for s, e, m in product(FEEDS, FEEDS, micros):
            repeats[f"{s}|{e}|{m}"] = _repeats(*(index[w, s, e, m][0] for w in windows))
        return dict(diagonal=diagonal, repeats=repeats)
