"""KuCoin minus Binance nominations at a fixed execution feed, using supplied rows."""
from collections import Counter
from decimal import Decimal as D, localcontext
from itertools import product


FEEDS = ("kucoin", "binance")
GROUPS = tuple(product(("full", "restart"), FEEDS, ("0", "200")))
STATUSES = {"blank", "busy", "late", "close", "open", "bought"}


def require(test, message):
    if not test:
        raise ValueError(message)


def dollars(value):
    return format(value, "f") if value else "0"


def load(case):
    sales = {r["decision"]: r for r in case["sales"]}
    require(len(sales) == len(case["sales"]), "Duplicate sale decision")
    book, held, by_id = {}, None, {}
    cash = D(8)
    for review in sorted(case["reviews"], key=lambda r: r["decision"]):
        d, symbol, status = (review[k] for k in ("decision", "symbol", "status"))
        require(d and d not in book and status in STATUSES, "Duplicate or unknown review")
        if held and held["exit"] < d:
            held = None
        require((status == "blank") == (not symbol), "Blank status mismatch")
        require((status == "busy") == (bool(symbol) and held is not None), "Occupancy mismatch")
        require((status == "bought") == (d in sales), "Funded review mismatch")
        book[d] = (symbol, status, held)
        if status == "bought":
            r = sales[d]
            require(symbol == r["symbol"] and d < r["entry"] <= r["exit"], "Purchase mismatch")
            credit, debit, net = (D(r[k]) for k in ("credit", "debit", "net"))
            require(all(x.is_finite() for x in (credit, debit, net)) and credit - debit == net,
                    "Sale net mismatch")
            cash += net
            by_id[d, symbol, r["entry"]] = r
            held = r
    require(len(by_id) == len(sales) and cash == D(case["cash"]), "Missing sale or incorrect cash")
    return book, by_id, cash


def explain(first, side, books, identities):
    """Backtrack occupied reviews until the first distinct nomination or other gate."""
    current = first
    links = []
    while True:
        d, symbol = current["decision"], current["symbol"]
        pick, status, active = books[1-side][d]
        cause = ("nomination" if pick != symbol else "occupancy" if status == "busy"
                 else "endpoint" if status == "bought" else status)
        links.append(dict(signal=FEEDS[side], decision=d, symbol=symbol, other_pick=pick,
                          other_status=status, cause=cause,
                          blocker_decision=active["decision"] if active else "",
                          blocker_symbol=active["symbol"] if active else "",
                          blocker_exit=active["exit"] if active else ""))
        if cause != "occupancy":
            break
        require(active and active["decision"] < d <= active["exit"], "Invalid blocking review")
        current, side = active, 1-side
        if (current["decision"], current["symbol"], current["entry"]) in identities:
            cause = "shared_exit_difference"
            break
    return dict(**links[0], entry=first["entry"], exit=first["exit"], reason=first["reason"],
                net=dollars(D(first["net"])), root=current["decision"], root_symbol=current["symbol"],
                root_cause=cause, depth=len(links)-1 + int(cause == "shared_exit_difference"))


def compare(k_case, b_case, restart):
    kr, ks, kc = load(k_case)
    br, bs, bc = load(b_case)
    require(kr.keys() == br.keys(), "Review calendars differ")
    shared = ks.keys() & bs.keys()
    ko, bo = ks.keys() - bs.keys(), bs.keys() - ks.keys()
    delta = sum((D(ks[i]["net"]) - D(bs[i]["net"]) for i in shared), D(0))
    kn = sum((D(ks[i]["net"]) for i in ko), D(0))
    bn = sum((D(bs[i]["net"]) for i in bo), D(0))
    require(kc - bc == delta + kn - bn, "Attribution differs from closing cash")
    result = dict(shared=len(shared), k_only=len(ko), b_only=len(bo), shared_delta=dollars(delta),
                  k_only_net=dollars(kn), b_only_net=dollars(bn), delta=dollars(kc-bc),
                  k_only_status=dict(Counter(br[i[0]][1] for i in sorted(ko))),
                  b_only_status=dict(Counter(kr[i[0]][1] for i in sorted(bo))))
    if restart:
        details = [explain(book[i], side, (kr, br), shared)
                   for side, book, unique in ((0, ks, ko), (1, bs, bo)) for i in unique]
        result["details"] = sorted(details, key=lambda r: (r["decision"], r["signal"]))
        result["shared_changes"] = [
            dict(decision=i[0], symbol=i[1], entry=i[2], k_exit=ks[i]["exit"], b_exit=bs[i]["exit"],
                 delta=dollars(D(ks[i]["net"])-D(bs[i]["net"])))
            for i in sorted(shared) if any(ks[i][k] != bs[i][k] for k in ("exit", "reason"))
            or any(D(ks[i][k]) != D(bs[i][k]) for k in ("units", "net"))]
    return result


def analyze(cases):
    require(set(cases) == {(w, s, e, m) for w, e, m in GROUPS for s in FEEDS},
            "Expected all 16 matched and crossed histories")
    with localcontext() as context:
        context.prec = 60
        return {"|".join((w, e, m)): compare(cases[w, "kucoin", e, m], cases[w, "binance", e, m],
                                             w == "restart") for w, e, m in GROUPS}
