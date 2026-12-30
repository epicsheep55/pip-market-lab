"""Cross-feed matches within each PIP-426 window and charge, using recorded facts only."""
import csv
import io
import json
from collections import Counter
from decimal import Decimal
from hashlib import sha256


AGREEMENT = "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
FEEDS = ("kucoin", "binance")
CHOICE = ("decision", "symbol")
INTERVAL = ("entry", "exit")
PATH = CHOICE + INTERVAL + ("reason",)
CLOSED = PATH + ("units",)
PRICES = ("buy", "sell")
PRICED = CLOSED + PRICES
FLOW = PRICED + ("debit", "credit", "net")
AMOUNTS = {"units", "buy", "sell", "debit", "credit", "net"}
KEYS = {
    "decision": ("decision",), "choice": CHOICE, "interval": INTERVAL,
    "exit": ("exit",), "path": PATH, "purchased_lot": CHOICE + ("units",),
    "closed_lot": CLOSED, "priced_lot": PRICED, "flow": FLOW,
}


def _check_inputs(sales, reviews, accounts, agreement):
    # Detect a changed in-memory argument even after the parent checked the files.
    raw = json.dumps(agreement, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    if sha256(raw.encode()).hexdigest() != AGREEMENT:
        raise ValueError("changed PIP-426 agreement")
    for table, rows in (("Sales", sales), ("Reviews", reviews), ("Accounts", accounts)):
        if len(rows) != agreement["verified"][table]:
            raise ValueError(f"{table} count mismatch")
        buf = io.StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        if sha256(buf.getvalue().encode()).hexdigest() != agreement["files"][table + ".csv"]:
            raise ValueError(f"{table} record mismatch")


def _case(rows, key):
    return [r for r in rows if (r["window"], r["feed"], r["micro"]) == key]


def _index(sales, reviews, accounts, agreement, key):
    ledger = _case(sales, key)
    log = _case(reviews, key)
    account, = _case(accounts, key)
    expected = agreement["comparisons"]["|".join(key)]["counts"]
    if Counter(r["status"] for r in log) != expected or len(ledger) != int(account["sales"]):
        raise ValueError("wrong case totals")
    if [r["decision"] for r in log] != sorted({r["decision"] for r in log}):
        raise ValueError("unordered or repeated review")
    if [_key(r, CHOICE) for r in log if r["status"] == "bought"] != [_key(r, CHOICE) for r in ledger]:
        raise ValueError("purchases and closed sales disagree")
    return {r["decision"]: r for r in log}, {r["decision"]: r for r in ledger}


def _key(row, fields):
    return tuple(Decimal(row[f]) if f in AMOUNTS else row[f] for f in fields)


def _counts(a, b):
    return {"both": len(a & b), "kucoin_only": len(a - b), "binance_only": len(b - a)}


def _difference(a, b, fields, *, match=(), common=False):
    """First differing decision and the number of such decisions under this match."""
    first = None
    count = 0
    clocks = a.keys() & b.keys() if common or match else a.keys() | b.keys()
    for t in sorted(clocks):
        left, right = a.get(t), b.get(t)
        if left and right:
            if _key(left, match) != _key(right, match) or _key(left, fields) == _key(right, fields):
                continue
        count += 1
        if first is None:
            first = {"decision": t}
            for feed, row in zip(FEEDS, (left, right)):
                first[feed] = None if row is None else {f: row[f] for f in ("symbol", *fields)}
    return {"count": count, "first": first}


def _compare(kucoin, binance):
    (ka, a), (kb, b) = kucoin, binance
    if ka.keys() != kb.keys():
        raise ValueError("review calendars disagree")
    counts = {"review": _counts(ka.keys(), kb.keys())}
    for name, fields in KEYS.items():
        counts[name] = _counts(*({_key(r, fields) for r in side.values()} for side in (a, b)))
    # Adding feed makes every cross-feed key distinct, even for equal flows.
    by_feed = {name: {"both": 0, **{
        feed + "_only": values["both"] + values[feed + "_only"] for feed in FEEDS
    }} for name, values in counts.items()}
    changes = {
        "review": _difference(ka, kb, ("symbol", "status")),
        "review_symbol": _difference(ka, kb, ("symbol",)),
        "review_status": _difference(ka, kb, ("status",)),
        "funded_choice": _difference(a, b, ("symbol",)),
        "funded_time": _difference(a, b, ()),
        "symbol_at_common_time": _difference(a, b, ("symbol",), common=True),
        "paid_flow": _difference(a, b, FLOW[1:]),
        "path_at_common_choice": _difference(a, b, INTERVAL + ("reason",), match=CHOICE),
        "exit_at_common_choice": _difference(a, b, ("exit",), match=CHOICE),
        "units_at_common_choice": _difference(a, b, ("units",), match=CHOICE),
        "units_at_common_path": _difference(a, b, ("units",), match=PATH),
        "buy_at_common_choice": _difference(a, b, ("buy",), match=CHOICE),
        "sell_at_common_choice": _difference(a, b, ("sell",), match=CHOICE),
        "prices_at_common_choice": _difference(a, b, PRICES, match=CHOICE),
        "prices_at_common_closed_lot": _difference(a, b, PRICES, match=CLOSED),
        "net_at_common_choice": _difference(a, b, ("net",), match=CHOICE),
        "net_at_common_priced_lot": _difference(a, b, ("net",), match=PRICED),
    }
    return {
        "first_slot": min(ka),
        "first_sale": {feed: {f: rows[min(rows)][f] for f in ("decision", "symbol", "entry", "exit")}
                       for feed, rows in zip(FEEDS, (a, b))},
        "shared_flows_ignoring_feed": [
            {f: a[t][f] for f in FLOW} for t in sorted(a.keys() & b.keys())
            if _key(a[t], FLOW) == _key(b[t], FLOW)
        ],
        "counts": counts, "with_feed": by_feed, "differences": changes,
    }


def proof(sales, reviews, accounts, agreement):
    _check_inputs(sales, reviews, accounts, agreement)
    return {
        window + "|" + micro: _compare(*(
            _index(sales, reviews, accounts, agreement, (window, feed, micro)) for feed in FEEDS
        ))
        for window in ("full", "restart") for micro in ("0", "200")
    }
