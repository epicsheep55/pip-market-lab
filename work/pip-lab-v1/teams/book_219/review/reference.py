"""Independent PIP-219 numerical reference. No communication, no live operations."""
import hashlib
import json
import re
from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction as F
from pathlib import Path


HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent.parent / "spot_fit_213"
RULE_SHA = "b7d1db0e2c2223ead33e1974795735df76aae3440b33b98928e2dbf50732e74d"
RATE_SHA = "7c70eb33bd7408f43a697cba945949b2c564abc43c9004054e6962d2f3e2ae76"
NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FIXED_BOTH = F(62, 10000)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pinned(filename, expected):
    raw = (ARCHIVE / filename).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "stale rule or fee input")
    source = json.loads(raw)
    items = {item["symbol"]: item for item in source["items"]}
    require(source["status"] == 200 and len(items) == len(NAMES) == len(source["items"]),
            "missing or repeated symbol")
    return items


@dataclass(frozen=True)
class Rule:
    tick: F
    step: F
    lower: F
    upper: F
    floor: F
    ceiling: F
    rate: F


def archived_rules():
    symbols = pinned("kucoin_rules.json", RULE_SHA)
    quotes = pinned("kucoin_quotes.json", RATE_SHA)
    rules = {}
    for coin in NAMES:
        symbol = coin + "-USDT"
        rule, quote = symbols[symbol], quotes[symbol]
        require(rule["enableTrading"] is True and rule["callauctionIsEnabled"] is False
                and rule["baseCurrency"] == coin
                and rule["quoteCurrency"] == rule["feeCurrency"] == "USDT",
                "unusable archived symbol")
        require(F(rule["takerFeeCoefficient"]) == F(quote["takerCoefficient"]) == 1
                and F(quote["takerFeeRate"]) == F(1, 1000), "inconsistent fee assumptions")
        rules[coin] = Rule(F(rule["priceIncrement"]), F(rule["baseIncrement"]),
                           F(rule["baseMinSize"]), F(rule["baseMaxSize"]),
                           max(F(rule["minFunds"]), F(rule["quoteMinSize"])),
                           F(rule["quoteMaxSize"]), F(quote["takerFeeRate"]))
    return rules


def exact_positive(text):
    require(type(text) is str and re.fullmatch(r"[0-9]{1,30}(?:\.[0-9]{1,30})?", text),
            "not a decimal string")
    amount = F(text)
    require(amount > 0, "nonpositive level")
    return amount


class Curve:
    """Piecewise-linear quote value on an ordered side of the public book."""

    def __init__(self, levels, rule, sign):
        require(type(levels) is list and 0 < len(levels) <= 20, "invalid depth")
        self.prices = []
        self.units = []
        self.values = []
        cumulative_q, cumulative_value = F(0), F(0)
        for level in levels:
            require(type(level) is list and len(level) == 2, "invalid level shape")
            price, size = map(exact_positive, level)
            require(price % rule.tick == size % rule.step == 0, "off-grid level")
            if self.prices:
                require((price - self.prices[-1]) * sign > 0, "invalid price order")
            cumulative_q += size
            cumulative_value += price * size
            self.prices.append(price)
            self.units.append(cumulative_q)
            self.values.append(cumulative_value)

    def gross(self, q):
        require(0 <= q <= self.units[-1], "outside displayed depth")
        if not q:
            return F(0), 0
        i = bisect_left(self.units, q)
        value = self.values[i] - (self.units[i] - q) * self.prices[i]
        return value, i + 1

    def lower_bound(self, q):
        """Asks only. For deeper quantities the final price supplies a bound."""
        if q > self.units[-1]:
            return self.values[-1] + (q - self.units[-1]) * self.prices[-1]
        return self.gross(q)[0]

    def buy(self, budget, rule):
        cap = budget / (1 + rule.rate)
        lo = 0
        hi = cap // (rule.step * self.prices[0]) + 1
        while hi - lo > 1:
            pivot = (hi + lo) // 2
            if self.lower_bound(pivot * rule.step) <= cap:
                lo = pivot
            else:
                hi = pivot
        q = lo * rule.step
        if q > self.units[-1]:
            return None
        require(self.gross(q)[0] <= cap < self.lower_bound(q + rule.step),
                "lot maximality failure")
        return q


class Book:
    def __init__(self, data, rule):
        self.ask = Curve(data["asks"], rule, 1)
        self.bid = Curve(data["bids"], rule, -1)
        self.a, self.b = self.ask.prices[0], self.bid.prices[0]
        require(self.b < self.a, "crossed or locked book")
        self.mid = (self.a + self.b) / 2
        self.half = (self.a - self.b) / 2


def priced_or_reason(budget_text, rule, opening, closing):
    budget = F(budget_text)
    require(budget > 0, "budget must be positive")
    if opening is None:
        return dict(status="entry_missing")
    q = opening.ask.buy(budget, rule)
    if q is None:
        return dict(status="ask_depth_unknown")
    row = dict(q=q)
    if not rule.lower <= q <= rule.upper:
        return dict(row, status="base_limit")
    spent, buy_levels = opening.ask.gross(q)
    if not rule.floor <= spent <= rule.ceiling:
        return dict(row, status="buy_value_limit")
    buy_fee = spent * rule.rate
    buy_impact = spent / q - opening.a
    buy_scale = 10000 / opening.mid
    row.update(spent=spent, buy_levels=buy_levels, buy_mid=opening.mid, buy_fee=buy_fee,
               cash_left=budget - spent - buy_fee, buy_half_bp=opening.half * buy_scale,
               buy_impact_bp=buy_impact * buy_scale,
               buy_bp=(spent / q - opening.mid) * buy_scale)
    if closing is None:
        return dict(row, status="exit_missing")
    if closing.bid.units[-1] < q:
        return dict(row, status="bid_depth_unknown")
    gross, sell_levels = closing.bid.gross(q)
    if not rule.floor <= gross <= rule.ceiling:
        return dict(row, status="sell_value_limit")
    sell_fee = gross * rule.rate
    sell_impact = closing.b - gross / q
    sell_scale = 10000 / closing.mid
    # Compute net by decomposing midpoint P&L, then independently balance cash.
    spread = q * (opening.half + closing.half)
    impact = q * (buy_impact + sell_impact)
    movement = q * (closing.mid - opening.mid)
    net = movement - spread - impact - sell_fee - buy_fee
    row.update(status="priced", gross=gross, sell_levels=sell_levels, sell_mid=closing.mid,
               sell_fee=sell_fee, recovered=gross - sell_fee,
               sell_half_bp=closing.half * sell_scale,
               sell_impact_bp=sell_impact * sell_scale,
               sell_bp=(closing.mid - gross / q) * sell_scale, mark_change=movement,
               spread_cost=spread, impact_cost=impact, net=net, net_fixed=net - FIXED_BOTH)
    row["within_10bp"] = max(row["buy_bp"], row["sell_bp"]) <= 10
    for leg in ("buy", "sell"):
        require(row[leg + "_bp"] == row[leg + "_impact_bp"] + row[leg + "_half_bp"],
                "spread plus impact mismatch")
        require(row[leg + "_impact_bp"] >= 0 and row[leg + "_half_bp"] > 0,
                "invalid spread or impact")
    require(row["cash_left"] >= 0 and budget + net == row["cash_left"] + row["recovered"],
            "cash conservation failure")
    if opening is closing:
        require(net < 0 and movement == 0, "nonnegative same-book change")
    return row
