"""PIP-432. Compare historical decisions within each feed and fee, without repricing."""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, localcontext
from itertools import product


STAMP = "%Y-%m-%dT%H:%MZ"
CUT, END = "2026-08-01T00:00Z", "2026-12-01T00:00Z"
PAIRS = tuple(product(("kucoin", "binance"), ("0", "200")))
CASES = [(window, *pair) for window in ("full", "restart") for pair in PAIRS]
CHOICE = ("decision", "symbol")
INTERVAL = ("entry", "exit")
PATH = CHOICE + INTERVAL + ("reason",)
LOT = PATH + ("units",)
PRICED = LOT + ("buy", "sell")
FLOW = PRICED + ("debit", "credit", "net")
KEYS = {
    "decision": ("decision",), "choice": CHOICE, "interval": INTERVAL,
    "path": PATH, "purchased_lot": CHOICE + ("units",), "closed_lot": LOT,
    "price": CHOICE + ("buy", "sell"), "priced_lot": PRICED,
    "net": CHOICE + ("net",), "flow": FLOW, "settled": CHOICE + ("settled",),
}
NUMBERS = ("units", "buy", "sell", "debit", "credit", "net", "settled")


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _number(s):
    try:
        d = Decimal(s)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("invalid amount") from exc
    _check(isinstance(s, str) and d.is_finite(), "invalid amount")
    return d


def _show(n):
    return format(n.normalize(), "f") if isinstance(n, Decimal) else n


def _group(rows):
    cases = {case: [] for case in CASES}
    for index, row in enumerate(rows):
        k = (row["window"], row["feed"], row["micro"])
        _check(k in cases, "unrecognized case")
        cases[k].append((index, row))
    return cases


def _case(window, sales, reviews, account):
    start = datetime(2025 if window == "full" else 2026, 8, 1)
    end = datetime(2026, 12, 1)
    _check(len(reviews) == (end - start).days * 4, "incomplete review calendar")
    calendar = {}
    for j, (index, row) in enumerate(reviews):
        d = row["decision"]
        _check(d == (start + timedelta(hours=6*j)).strftime(STAMP), "review clock")
        status = row["status"]
        _check(status in {"blank", "bought", "busy", "close", "open", "late"}
               and (status == "blank") == (row["symbol"] == ""), "review label")
        calendar[d] = dict(row, review_index=index, sale_index=None)
    bought = [d for d, row in calendar.items() if row["status"] == "bought"]
    _check(bought == [row["decision"] for _, row in sales], "sale order or missing purchase")
    _check(str(len(sales)) == account["sales"] and account["unresolved"] == account["missing"] == "0"
           and _number(account["outstanding_debit"]) == 0, "incomplete account")

    cash = opening = Decimal(8)
    prior_exit = ""
    carry = None
    matched = {}
    for index, row in sales:
        d = row["decision"]
        review = calendar[d]
        _check(row["symbol"] == review["symbol"] and prior_exit < d, "wrong review or overlap")
        entry = datetime.strptime(d, STAMP) + timedelta(hours=1)
        exit_at = datetime.strptime(row["exit"], STAMP)
        hours = (exit_at - entry) // timedelta(hours=1)
        _check(row["entry"] == entry.strftime(STAMP) and exit_at.strftime(STAMP) == row["exit"]
               and exit_at.minute == 0 and entry + timedelta(hours=72) < end
               and ((row["reason"] == "time" and hours == 72)
                    or (row["reason"] == "stop" and 0 <= hours < 72)), "sale clock")
        prior_exit = row["exit"]
        sale = dict(row, review_index=review["review_index"], sale_index=index)
        review["sale_index"] = index
        for key in NUMBERS:
            sale[key] = _number(row[key])
        _check(all(sale[k] > 0 for k in ("units", "buy", "sell", "debit"))
               and sale["credit"] >= 0 and cash >= sale["debit"], "invalid recorded lot")
        _check(sale["credit"] - sale["debit"] == sale["net"]
               and cash + sale["net"] == sale["settled"], "cash discontinuity")
        if d >= CUT:
            matched[d] = sale
        elif row["exit"] < CUT:
            opening = sale["settled"]
        else:
            _check(row["entry"] < CUT and carry is None, "unexpected boundary position")
            opening = cash - sale["debit"]
            carry = _record(sale, PATH + ("debit", "credit", "settled"))
            carry["cash_before_purchase"] = _show(cash)
        cash = sale["settled"]
    _check(cash == _number(account["cash"]) == _number(account["remaining_cash"]), "ending cash")
    slots = {d: r for d, r in calendar.items() if d >= CUT}
    _check(len(slots) == 122 * 4, "wrong matched window")
    return slots, matched, {"cash_before_first_slot": _show(opening), "position": carry}


def _record(row, fields):
    if row is None:
        return None
    return {k: _show(row[k]) for k in ("review_index", "sale_index", *fields)}


def _compare(full, restart, fields):
    def values(rows):
        return {d: tuple(row[k] for k in fields) for d, row in rows.items()}
    a, b = values(full), values(restart)
    left, right = set(a.values()), set(b.values())
    _check(len(left) == len(a) and len(right) == len(b), "duplicate match key")
    d = next((d for d in sorted(a.keys() | b.keys()) if a.get(d) != b.get(d)), None)
    first = None if d is None else {
        "decision": d, "full": _record(full.get(d), fields), "restart": _record(restart.get(d), fields)}
    return {"shared": len(left & right), "full_only": len(left - right),
            "restart_only": len(right - left), "first": first}


def proof(sales, reviews, accounts, agreement):
    _check(agreement["study"] == "PIP-426" and agreement["missing"] == agreement["unresolved"] == 0
           and agreement["entry_delay_hours"] == 1 and agreement["hold_hours"] == 72
           and agreement["verified"] == {"Sales": len(sales), "Reviews": len(reviews),
                                         "Accounts": len(accounts)}, "wrong study or counts")
    ss, rr, aa = map(_group, (sales, reviews, accounts))
    _check(all(len(a) == 1 for a in aa.values()), "duplicate or missing account")
    pairs = {}
    with localcontext() as ctx:
        ctx.prec = 60
        for feed, micro in PAIRS:
            cases = {}
            for window in ("full", "restart"):
                k = (window, feed, micro)
                cases[window] = _case(window, ss[k], rr[k], aa[k][0][1])
            f, r = cases["full"], cases["restart"]
            status = ("decision", "status", "symbol")
            pairs[feed + "|" + micro] = {
                "opening": {w: c[2] for w, c in cases.items()},
                "first_review": {w: _record(next(iter(c[0].values())), status) for w, c in cases.items()},
                "first_sale": {w: _record(next(iter(c[1].values()), None), PATH) for w, c in cases.items()},
                "exit_labels": {w: {label: sum(x["reason"] == label for x in c[1].values())
                                    for label in ("time", "stop")} for w, c in cases.items()},
                "slot": _compare(f[0], r[0], ("decision",)),
                "review": _compare(f[0], r[0], status),
                **{name: _compare(f[1], r[1], key) for name, key in KEYS.items()},
            }
    return {"start": CUT, "end_exclusive": END, "days": 122,
            "indices": "Zero-based source data rows, excluding headers.",
            "scope": "Decision UTC within each feed and fee. Earlier decisions crossing the reset are shown only in opening positions. Flow excludes cumulative cash.",
            "pairs": pairs}
