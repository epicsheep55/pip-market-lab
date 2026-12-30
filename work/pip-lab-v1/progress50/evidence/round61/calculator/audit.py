"""PIP-432. Exact settlement checks on supplied accounts, without repricing."""
from collections import Counter
from fractions import Fraction
from itertools import product
import re


_KEYS = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
_DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


def _require(test, message):
    if not test:
        raise ValueError(message)


def _number(row, field):
    s = row.get(field)
    _require(type(s) is str and _DECIMAL.fullmatch(s), "missing or malformed " + field)
    return Fraction(s)


def _partition(records):
    groups = {k: [] for k in _KEYS}
    for r in records:
        _require(type(r) is dict, "invalid row")
        key = tuple(r.get(k) for k in ("window", "feed", "micro"))
        _require(all(type(k) is str for k in key) and key in groups, "invalid account key")
        groups[key].append(r)
    return groups


def _account(key, sales, reviews, a):
    window, feed, micro = key
    _require(a.get("missing") == a.get("unresolved") == "0" and a.get("problem") == ""
             and _number(a, "outstanding_debit") == 0, "missing or outstanding settlement")
    statuses = Counter(r.get("status") for r in reviews)
    _require(set(statuses) <= {"blank", "busy", "close", "late", "open", "bought"},
             "unknown review status")
    _require(len(reviews) == 4 * (487 if window == "full" else 122), "review count")
    for status in ("close", "open"):
        _require(a.get("refused_" + status) == str(statuses[status]), "refusal count")
    funded = [(r.get("decision"), r.get("symbol")) for r in reviews if r["status"] == "bought"]
    _require(a.get("sales") == str(len(sales)) and len(funded) == len(sales),
             "sale or funded review count")
    cash = peak = Fraction(8)
    gross = costs = drawdown = Fraction(0)
    stops = positive = 0
    extra = Fraction(int(micro), 1_000_000)
    previous_exit = ""
    for r, appointment in zip(sales, funded):
        decision, symbol = appointment
        _require(type(decision) is str and type(symbol) is str and symbol
                 and (r.get("decision"), r.get("symbol")) == appointment,
                 "sale differs from the funded review")
        _require(type(r.get("entry")) is str and type(r.get("exit")) is str
                 and previous_exit < decision < r["entry"] <= r["exit"],
                 "unsettled account or displaced sale")
        previous_exit = r["exit"]
        _require(r.get("reason") in ("stop", "time"), "unresolved sale")
        units, buy, sell, debit, credit = (_number(r, k) for k in
                                           ("units", "buy", "sell", "debit", "credit"))
        _require(min(units, buy, sell, debit, credit) > 0, "nonpositive units, price or flow")
        principal, proceeds = units * buy, units * sell
        cap = min(Fraction(62, 100), cash / 10)
        _require(_number(r, "cap") == cap and principal >= Fraction(42, 100)
                 and debit <= cap and debit <= cash, "purchase bounds")
        _require(debit == principal * Fraction(1001, 1000) + extra, "incorrect debit")
        _require(credit == proceeds * Fraction(999, 1000) - extra, "incorrect credit")
        net = credit - debit
        _require(_number(r, "net") == net, "incorrect net")
        cash = cash - debit + credit
        _require(_number(r, "settled") == cash, "cash path differs")
        peak = max(peak, cash)
        drawdown = max(drawdown, peak - cash)
        # Gross is a supplied unadjusted result. No source marks are inferred.
        unadjusted = _number(r, "gross")
        _require(unadjusted >= proceeds - principal, "gross below adjusted price result")
        gross += unadjusted
        costs += unadjusted - net
        positive += net > 0
        stops += r["reason"] == "stop"
    for field, expected in (("cash", cash), ("remaining_cash", cash), ("gross", gross),
                            ("cost", costs), ("drawdown", drawdown)):
        _require(_number(a, field) == expected, "incorrect account " + field)
    _require(a.get("positive") == str(positive) and a.get("stops") == str(stops),
             "positive or stop count")
    return dict(window=window, feed=feed, micro=micro, sales=len(sales), cash=a["cash"],
                positive=positive, stops=stops)


def proof(sales, reviews, accounts, agreement):
    """Raise ValueError at the first discrepancy. Keep the eight balances separate."""
    _require(type(agreement) is dict and agreement.get("study") == "PIP-426", "study identity")
    for field in ("missing", "unresolved"):
        _require(type(agreement.get(field)) is int and agreement[field] == 0, "agreement " + field)
    sizes = {"Accounts": 8, "Reviews": 9744, "Sales": 420}
    _require(agreement.get("verified") == sizes, "incorrect agreement counts")
    for name, table in (("Accounts", accounts), ("Reviews", reviews), ("Sales", sales)):
        _require(type(table) is list and len(table) == sizes[name], "incorrect " + name + " length")
    trades, slots, balances = map(_partition, (sales, reviews, accounts))
    checks = []
    for key in _KEYS:
        _require(len(balances[key]) == 1, "duplicate or missing balance")
        checks.append(_account(key, trades[key], slots[key], balances[key][0]))
    return dict(accounts=len(checks), sales=len(sales), missing=0, unresolved=0, checks=checks)
