"""Verify each purchase against its archived lag and audit the cash ledger."""
from datetime import datetime, timedelta
from decimal import Decimal as D


CAP = D(".62")
END = "2026-12-01T00:00Z"
TERMS = ("units", "buy", "sell", "debit", "credit", "net", "gross", "cap")


def _lot(row):
    return (row["symbol"], row["entry"], row["exit"], row["reason"],
            *(D(row[k]) for k in TERMS))


def _archive(cases):
    lots = {}
    for (_, feed, micro), legs in cases.items():
        for lag, leg in legs.items():
            for row in leg["sales"]:
                key = (feed, micro, str(lag), row["decision"])
                terms = _lot(row)
                if _lot(lots.setdefault(key, row)) != terms:
                    raise ValueError("inconsistent archived terms between windows")
    return lots


def _audit(key, path, lots):
    _, feed, micro, policy = key
    fee = D(micro) / 1000000
    halt = path["halt"]
    sales = {r["decision"]: r for r in path["sales"]}
    if len(sales) != len(path["sales"]):
        raise ValueError("duplicate acquisition")
    settled = minimum = free = D(8)
    margin = settled / 10 - CAP
    open_sale = None

    def settle():
        nonlocal settled, minimum, margin, open_sale
        settled += D(open_sale["credit"]) - D(open_sale["debit"])
        if D(open_sale["settled"]) != settled:
            raise ValueError("incorrect settled balance")
        minimum = min(minimum, settled)
        margin = min(margin, settled / 10 - CAP)
        open_sale = None

    previous = ""
    for review in path["reviews"]:
        t = review["decision"]
        if t <= previous or (halt and t > halt):
            raise ValueError("review outside chronological prefix")
        previous = t
        if open_sale and open_sale["exit"] < t:
            settle()
        if t == halt:
            break
        status, lag = review["status"], review["lag"]
        instant = datetime.fromisoformat(t)
        expected_lag = {"one": 1, "two": 2, "odd": 1 + instant.day % 2,
                        "even": 2 - instant.day % 2}[policy]
        if lag != str(expected_lag):
            raise ValueError("incorrect policy lag")
        start = instant + timedelta(hours=expected_lag)
        blocked = ("blank" if not review["symbol"] else "busy" if open_sale else "late"
                   if start + timedelta(hours=24) >= datetime.fromisoformat(END) else "")
        if blocked:
            if status != blocked:
                raise ValueError("review inconsistent with occupancy or timing")
            continue
        margin = min(margin, settled / 10 - CAP)
        if settled / 10 < CAP:
            raise ValueError("unsupported sizing on free review")
        if status in ("close", "open"):
            continue
        if status != "bought":
            raise ValueError("invalid status on a free review")
        source = lots[feed, micro, lag, t]
        row = sales.pop(t, None)
        if row is None:
            if not halt or source["exit"] < halt:
                raise ValueError("missing settlement")
            row = dict(source, lag=lag)
        if (row["lag"] != lag or row["symbol"] != review["symbol"]
                or _lot(source) != _lot(row)):
            raise ValueError("purchase differs from archived lot")
        if (start != datetime.fromisoformat(row["entry"]) or row["exit"] < row["entry"]
                or row["exit"] >= END):
            raise ValueError("invalid acquisition or sale timing")
        units, buy, sell, debit, credit, net, gross, cap = (D(row[k]) for k in TERMS)
        principal = units * buy
        if (cap != CAP or not D(".42") <= principal < debit <= cap
                or principal * D("1.001") + fee != debit
                or units * sell * D(".999") - fee != credit or credit - debit != net):
            raise ValueError("invalid purchase or sale accounting")
        free = min(free, settled - debit)
        open_sale = row

    if open_sale and (not halt or open_sale["exit"] < halt):
        settle()
    outstanding = D(open_sale["debit"]) if open_sale else D(0)
    if sales or (halt and path["cash"] is not None) or (not halt and D(path["cash"]) != settled):
        raise ValueError("unmatched or projected cash")
    return {k: format(v, "f") for k, v in dict(min_free=free, min_settled=minimum,
            cap_margin=margin, outstanding=outstanding, net=settled - 8).items()}


def analyze(cases, paths):
    archive = _archive(cases)
    return {"|".join(key): _audit(key, path, archive) for key, path in sorted(paths.items())}
