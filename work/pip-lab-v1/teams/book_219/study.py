"""PIP-219 deterministic decimal book arithmetic and fixed observation grid. No I/O."""
from collections import Counter
from decimal import Decimal as D, getcontext
from statistics import median

getcontext().prec = 96
ASSETS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
SLOTS = ("0030", "0430", "0830", "1230", "1630", "2030")
BUDGETS = ("3100", "0.62")
FEE = D("0.001")
FIXED = D("0.003100")
BP = D(10_000)
ZERO = D(0)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def public_rules(symbols, tickers):
    """Only the fixed seven older records supply rules. Never import old prices."""
    check(symbols["status"] == tickers["status"] == 200, "input status")
    names = {a + "-USDT" for a in ASSETS}
    for source in symbols, tickers:
        check(len(source["items"]) == 7 and {r["symbol"] for r in source["items"]} == names,
              "pair roster")
    rates = {r["symbol"]: r for r in tickers["items"]}
    rules = {}
    for item in symbols["items"]:
        asset = item["baseCurrency"]
        check(item["symbol"] == asset + "-USDT" and item["enableTrading"] is True
              and item["quoteCurrency"] == item["feeCurrency"] == "USDT", "pair terms")
        rate = rates[item["symbol"]]
        check(D(item["takerFeeCoefficient"]) == D(rate["takerCoefficient"]) == 1
              and D(rate["takerFeeRate"]) == FEE, "rate or coefficient")
        rule = {k: D(item[k]) for k in ("baseIncrement", "priceIncrement", "baseMinSize",
                "baseMaxSize", "quoteMinSize", "quoteMaxSize", "minFunds")}
        check(all(x > 0 for x in rule.values()), "invalid rule")
        rules[asset] = rule
    return rules


def display(value):
    if isinstance(value, D):
        return format(value, "f")
    return value


def levels(book, side):
    return [(D(price), D(units)) for price, units in book[side]]


def midpoint(book):
    return (D(book["asks"][0][0]) + D(book["bids"][0][0])) / 2


def acquire(asks, step, budget):
    """Each level has an integral lot count. Return None if the budget outlasts the book."""
    quantity = spent = ZERO
    count = 0
    for price, size in asks:
        available = budget - (1 + FEE) * spent
        lots = available // (price * step * (1 + FEE))
        take = min(size, lots * step)
        if take:
            quantity += take
            spent += take * price
            count += 1
        if take < size:
            break
    else:
        # The last price supplies a conservative lower bound for the next increment.
        if (spent + asks[-1][0] * step) * (1 + FEE) <= budget:
            return None
    check(spent * (1 + FEE) <= budget and quantity % step == 0, "overspend or partial lot")
    return quantity, spent, count


def sell(bids, quantity):
    remaining, gross = quantity, ZERO
    for count, (price, size) in enumerate(bids, 1):
        take = min(remaining, size)
        remaining -= take
        gross += take * price
        if not remaining:
            return gross, count
    return None


def value_screen(amount, rule):
    return max(rule["minFunds"], rule["quoteMinSize"]) <= amount <= rule["quoteMaxSize"]


def effects(q, mid, top, value, side):
    notional = q * mid
    sign = 1 if side == "buy" else -1
    half = sign * q * (top - mid)
    impact = sign * (value - q * top)
    fee = FEE * value
    check(notional > 0 and half > 0 and impact >= 0, "inconsistent book")
    return {
        side + "_mid": mid,
        side + "_vwap": value / q,
        side + "_fee": fee,
        side + "_half_bp": BP * half / notional,
        side + "_impact_bp": BP * impact / notional,
        side + "_bp": BP * (half + impact) / notional,
        side + "_total_bp": BP * (half + impact + fee) / notional,
        side + "_within_10bp": BP * (half + impact) <= 10 * notional,
        side + "_within_20bp": BP * (half + impact + fee) <= 20 * notional,
    }


def estimate(entry, exit_book, rule, budget):
    """Keys for unmeasured cash values remain absent, never zero."""
    if entry is None:
        return {"status": "entry_missing"}
    asks = levels(entry, "asks")
    result = acquire(asks, rule["baseIncrement"], budget)
    if result is None:
        return {"status": "ask_depth_unknown"}
    q, spent, buy_levels = result
    if not rule["baseMinSize"] <= q <= rule["baseMaxSize"]:
        return {"status": "base_limit", "q": q}
    if not value_screen(spent, rule):
        return {"status": "buy_value_limit", "q": q}
    m = midpoint(entry)
    cash_left = budget - spent * (1 + FEE)
    row = {"q": q, "spent": spent, "buy_levels": buy_levels, "cash_left": cash_left,
           **effects(q, m, asks[0][0], spent, "buy")}
    if exit_book is None:
        return {**row, "status": "exit_missing"}
    bids = levels(exit_book, "bids")
    sale = sell(bids, q)
    if sale is None:
        return {**row, "status": "bid_depth_unknown"}
    gross, sell_levels = sale
    if not value_screen(gross, rule):
        return {**row, "status": "sell_value_limit"}
    n = midpoint(exit_book)
    recovered = gross * (1 - FEE)
    net = recovered + cash_left - budget
    mark = q * (n - m)
    half_spreads = q * (asks[0][0] - m + n - bids[0][0])
    impact = (spent - q * asks[0][0]) + (q * bids[0][0] - gross)
    check(net == mark - half_spreads - impact - FEE * (spent + gross), "cash mismatch")
    row.update(effects(q, n, bids[0][0], gross, "sell"))
    row.update(status="priced", gross=gross, sell_levels=sell_levels, recovered=recovered,
               exit_cash=recovered + cash_left, net=net, net_fixed=net - 2 * FIXED,
               mark_change=mark, spread_cost=half_spreads, impact_cost=impact,
               total_fees=FEE * (spent + gross), elapsed_ms=exit_book["time"] - entry["time"],
               within_10bp=row["buy_within_10bp"] and row["sell_within_10bp"],
               within_20bp=row["buy_within_20bp"] and row["sell_within_20bp"])
    return row


def compute(books, rules):
    """Exactly 84 immediate and 70 next-clock rows, including explicit gaps."""
    result = []
    for i, slot in enumerate(SLOTS):
        for asset in ASSETS:
            entry = books.get((slot, asset))
            for budget in BUDGETS:
                for h, target in enumerate(SLOTS[i:i + 2]):
                    row = dict(slot=slot, asset=asset, budget=budget,
                               horizon=("now", "4h")[h], exit_slot=target)
                    row.update(estimate(entry, books.get((target, asset)), rules[asset], D(budget)))
                    if row["status"] == "priced":
                        if h:
                            check(14_100_000 < row["elapsed_ms"] < 14_700_000, "nonadjacent")
                        else:
                            check(row["mark_change"] == 0 and row["net"] < 0, "immediate cash")
                    result.append({k: display(v) for k, v in row.items()})
    check(len(result) == 154, "observation grid")
    return result


def stats(values):
    nums = list(map(D, values))
    return None if not nums else {k: display(f(nums)) for k, f in
                                  (("min", min), ("median", median), ("max", max))}


def describe(rows):
    good = [r for r in rows if r["status"] == "priced"]
    result = dict(planned=len(rows), statuses=dict(sorted(Counter(r["status"] for r in rows).items())),
                  priced=len(good), unpriced=len(rows) - len(good),
                  priced_both_within_10bp=sum(r["within_10bp"] for r in good),
                  priced_both_within_20bp=sum(r["within_20bp"] for r in good))
    for side in "buy", "sell":
        usable = [r for r in rows if side + "_bp" in r]
        worst = max(usable, key=lambda r: D(r[side + "_bp"]), default=None)
        result[side] = {
            "measured": len(usable), "unmeasured": len(rows) - len(usable),
            "over_10bp": sum(not r[side + "_within_10bp"] for r in usable),
            "over_20bp_with_fee": sum(not r[side + "_within_20bp"] for r in usable),
            "multiple_levels": sum(r[side + "_levels"] > 1 for r in usable),
            "worst": None if worst is None else dict(asset=worst["asset"], slot=worst["slot"],
                                                       exit_slot=worst["exit_slot"]),
            **{k: stats(r[side + "_" + k] for r in usable)
               for k in ("bp", "half_bp", "impact_bp", "total_bp")}}
    known_failure = (any(result[s]["over_10bp"] for s in ("buy", "sell"))
                     or any(r["status"].endswith("_limit") for r in rows))
    result["uniform_screen"] = ("disproved" if known_failure else
                                "unresolved" if len(good) < len(rows) else "within_visible_sample")
    result["cash"] = {k: stats(r[k] for r in good) for k in ("spent", "cash_left", "recovered",
                      "spread_cost", "impact_cost", "total_fees", "mark_change", "net", "net_fixed")}
    positive = [r for r in good if D(r["net"]) > 0]
    best = max(positive, key=lambda r: D(r["net"]), default=None)
    result.update(positive=len(positive), negative=sum(D(r["net"]) < 0 for r in good),
                  flat=sum(D(r["net"]) == 0 for r in good),
                  positive_after_fixed=sum(D(r["net_fixed"]) > 0 for r in good),
                  largest_gain=None if best is None else {k: best[k] for k in ("asset", "slot", "net")},
                  positive_without_largest=max(0, len(positive) - 1))
    return result


def summarize(rows):
    summary = {}
    for h in "now", "4h":
        groups = {budget: [r for r in rows if r["horizon"] == h and r["budget"] == budget]
                  for budget in BUDGETS}
        summary[h] = {budget: describe(subset) for budget, subset in groups.items()}
        pairs = [(x, y) for x, y in zip(*groups.values(), strict=True)
                 if x["status"] == y["status"] == "priced"]
        check(all((x["slot"], x["asset"]) == (y["slot"], y["asset"]) for x, y in pairs),
              "mismatched pairing")
        differences = {side + "_bp": stats(D(x[side + "_bp"]) - D(y[side + "_bp"])
                                            for x, y in pairs) for side in ("buy", "sell")}
        summary[h]["paired_large_minus_small"] = {"n": len(pairs), **differences}
    return summary
