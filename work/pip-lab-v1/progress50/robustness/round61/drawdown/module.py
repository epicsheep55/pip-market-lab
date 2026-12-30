"""Verify recorded cash flows, lot limits and joint adverse tick feasibility."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path


PIN = "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"


def _rules():
    data = (Path(__file__).resolve().parents[4] / "teams/quantity_hold/Rules.json").read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("lot rules do not match the frozen terms")
    return {k: {field: D(v) for field, v in rule.items()} for k, rule in json.loads(data).items()}


def _check_gross(q, buy, sell, tick, gross, reason):
    # ceil(b_raw*1.001/tick) and floor(s_raw*.999/tick) imply
    # a closed lower and open upper bound for q*(s_raw-b_raw).
    lower = F(sell) / F(".999") - F(buy) / F("1.001")
    upper = F(sell + tick) / F(".999") - F(buy - tick) / F("1.001")
    change = F(gross) / F(q)
    if not lower <= change < upper:
        raise ValueError("gross movement incompatible with adverse ticks")
    if reason == "stop":
        threshold = F(buy) * F(".85")
        if F(sell) / F(".999") > threshold or change >= threshold - F(buy - tick) / F("1.001"):
            raise ValueError("sale inconsistent with stop ceiling")


def _account(key, case, rules):
    window, signal, execution, micro = key
    fee = D(micro) / 1000000
    cash = minimum = D(8)
    gross = net = D(0)
    last = None
    start = datetime.fromisoformat(("2025" if window == "full" else "2026") + "-08-01T00:00Z")
    end = datetime.fromisoformat("2026-12-01T00:00Z")
    purchased = [(r["decision"], r["symbol"]) for r in case["reviews"] if r["status"] == "bought"]
    if purchased != [(r["decision"], r["symbol"]) for r in case["sales"]]:
        raise ValueError("purchase and settlement lists disagree")
    for row in case["sales"]:
        d, e, x = (datetime.fromisoformat(row[k]) for k in ("decision", "entry", "exit"))
        expired = e + timedelta(hours=72)
        if (not start <= d < end or e != d + timedelta(hours=1) or expired >= end
                or not e <= x <= expired or (last is not None and d <= last)
                or row["reason"] != ("time" if x == expired else "stop")):
            raise ValueError("invalid position timing")
        last = x
        rule = rules[row["symbol"]]
        q, buy, sell, debit, credit, change, raw, settled, cap = (
            D(row[k]) for k in ("units", "buy", "sell", "debit", "credit", "net",
                               "gross", "settled", "cap"))
        step, tick = rule["step"], rule["tick"]
        entry_value, exit_value = q * buy, q * sell
        floor = max(rule["quote_min"], rule["min_funds"])
        stressed = (buy * D(".85") * D(".999") // tick) * tick
        if (not rule["minimum"] <= q <= rule["maximum"] or q % step or buy % tick or sell % tick
                or not max(floor, D(".42")) <= entry_value <= rule["quote_max"]
                or not floor <= exit_value <= rule["quote_max"]
                or not floor <= stressed * q <= rule["quote_max"]):
            raise ValueError("quantity, tick or notional outside the lot rules")
        if (cap != min(D(".62"), cash / 10) or debit > cap
                or (q + step) * buy * D("1.001") + fee <= cap):
            raise ValueError("incorrect purchase size or cap")
        if (debit != entry_value * D("1.001") + fee or credit != exit_value * D(".999") - fee
                or credit - debit != change):
            raise ValueError("fee or net mismatch")
        _check_gross(q, buy, sell, tick, raw, row["reason"])
        cash -= debit
        minimum = min(minimum, cash)
        cash += credit
        if cash != settled:
            raise ValueError("unreconciled sale balance")
        gross += raw
        net += change
    if cash != D(case["cash"]) or cash != 8 + net:
        raise ValueError("unreconciled closing cash")
    totals = dict(net=net, gross=gross, cost=gross - net, min_free=minimum, cash=cash)
    return dict(sales=len(purchased), **{k: format(v, "f") for k, v in totals.items()})


def analyze(cases):
    rules = _rules()
    return {"|".join(key): _account(key, case, rules) for key, case in sorted(cases.items())}
