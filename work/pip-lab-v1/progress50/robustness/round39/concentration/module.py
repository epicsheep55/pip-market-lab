"""Attribute recorded 24-hour net differences by extra charge. No new orders."""
from decimal import Decimal as D
from itertools import product


FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
HOURS = (1, 4, 12, 24)
DEPENDENCIES = ("other_pick", "active_decision", "active_symbol", "active_exit", "root", "depth")
LABELS = ("pair", "cause", "other_status")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def extract(r):
    require(r["signal"] == r["execution"] and r["window"] == "restart" and r["mode"] == "daily"
            and r["pair"] in ("shared", "unshared"), "Wrong cohort")
    require(set(r["marks"]) == set(HOURS), "Missing mark")
    q, buy, sell, debit, credit, net, c1, o1 = (
        D(r[k]) for k in ("units", "buy", "sell", "debit", "credit", "net", "c1", "o1"))
    require(all(x.is_finite() for x in (q, buy, sell, debit, credit, net, c1, o1))
            and min(q, buy, sell, c1, o1) > 0, "Missing amount")
    charge = D(r["micro"]) / 1000000
    require(debit == q * buy * D("1.001") + charge and credit == q * sell * D(".999") - charge
            and net == credit - debit, "Charge or net mismatch")
    prices, endpoints = [], []
    for h in HOURS:
        m = r["marks"][h]
        require((m["feed"], m["horizon"]) == (r["signal"], str(h)) and
                all(m[k] == r[k] for k in ("decision", "symbol", "entry", "micro")) and
                D(m["units"]) == q and D(m["buy"]) == buy, "Wrong mark identity")
        raw = D(m["raw_exit"])
        require(m["exit"] and m["reason"] in ("time", "stop") and raw > 0 and
                D(m["sell"]) > 0 and D(m["gross"]) == q * (raw - o1), "Wrong raw mark")
        prices.append((raw, D(m["sell"])))
        endpoints.append((m["exit"], m["reason"], m["gap"]))
    require((m["exit"], m["reason"]) == (r["exit"], r["reason"]) and
            all(D(m[k]) == D(r[k]) for k in ("sell", "credit", "net", "gross")), "Wrong daily mark")
    return dict(q=q, buy=buy, sell=sell, net=net, pair=r["pair"],
                dependencies=tuple(r[k] for k in DEPENDENCIES),
                labels=tuple(r[k] for k in LABELS),
                prices=(c1, o1, buy, tuple(prices)), endpoints=tuple(endpoints),
                endpoint=(buy, prices[-1], endpoints[-1]))


def compare(base, extra):
    common = base.keys() & extra.keys()
    left = base.keys() - extra.keys()
    right = extra.keys() - base.keys()
    result = dict(base_only=len(left), extra_only=len(right), common=len(common))
    for label, key in (("changed_units", "q"), ("changed_endpoint", "endpoint"),
                       ("dependencies_changed", "dependencies"), ("labels_changed", "labels"),
                       ("price_fields_changed", "prices"), ("mark_labels_changed", "endpoints")):
        result[label] = sum(base[d][key] != extra[d][key] for d in common)
    repeated = ("dependencies", "labels", "prices", "endpoints")
    result["repeated_context"] = sum(all(base[d][k] == extra[d][k] for k in repeated) for d in common)
    fixed = D("-.0004") * len(common) if common else D(0)
    size = endpoint = D(0)
    for d in common:
        a, b = base[d], extra[d]
        size_change = (b["q"] - a["q"]) * (a["sell"] * D(".999") - a["buy"] * D("1.001"))
        price_change = b["q"] * ((b["sell"] - a["sell"]) * D(".999")
                                  - (b["buy"] - a["buy"]) * D("1.001"))
        require(b["net"] - a["net"] == size_change + price_change - D(".0004"),
                "Common trade mismatch")
        size += size_change
        endpoint += price_change
    membership = sum((extra[d]["net"] for d in right), D(0)) - sum((base[d]["net"] for d in left), D(0))
    original = sum((r["net"] for r in base.values()), D(0))
    charged = sum((r["net"] for r in extra.values()), D(0))
    delta = charged - original
    require(delta == fixed + size + endpoint + membership, "Unreconciled change")
    for label, value in dict(base_net=original, extra_net=charged, net_change=delta, fixed=fixed,
                             size_effect=size, endpoint_effect=endpoint, membership_effect=membership).items():
        result[label] = format(value, "f")
    return result


def analyze(rows):
    books = {key: {} for key in product(FEEDS, FEES)}
    seen = set()
    for r in rows:
        key = r["signal"], r["micro"]
        ident = r["decision"], r["symbol"], r["entry"]
        require(key in books and all(ident) and (key, ident[0]) not in seen, "Missing or duplicate identity")
        seen.add((key, ident[0]))
        books[key][ident] = extract(r)
    require(all(len(book) == 35 and sum(r["pair"] == "shared" for r in book.values()) == 27
                for book in books.values()), "Expected 27 shared and 8 unshared per fee and feed")
    out = {}
    for feed, other in (FEEDS, FEEDS[::-1]):
        for fee in FEES:
            for d, r in books[feed, fee].items():
                require((r["pair"] == "shared") == (d in books[other, fee]), "Incorrect shared label")
        out[feed] = {}
        for group in ("all", "shared", "unshared"):
            a, b = ({d: v for d, v in books[feed, fee].items() if group == "all" or v["pair"] == group}
                    for fee in FEES)
            out[feed][group] = compare(a, b)
        for field in ("base_net", "extra_net", "net_change"):
            require(D(out[feed]["all"][field]) ==
                    D(out[feed]["shared"][field]) + D(out[feed]["unshared"][field]),
                    "Shared and unshared totals differ")
    return out
