"""PIP-470 single freed nomination only. No downstream purchases are priced."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import io
import json

LAB = Path(__file__).resolve().parents[4]
FEEDS = ("kucoin", "binance")
KEYS = tuple(product(FEEDS, FEEDS, ("0", "200")))
OMIT = "2025-10-08T18:00Z"
FREE = "2025-10-09T00:00Z"
NEXT = "2025-10-12T00:00Z"
CLOCK = datetime.fromisoformat(FREE)
HOUR = timedelta(hours=1)
UP, DOWN = D("1.001"), D("0.999")
LOCKS = {
    "live33/challenge/next/Scope.md": "64e2066775fdcd73c0ed6b93bd8cdf12c654d71460ab9dddeb74aa0e2a04f389",
    "live33/dataset/Ready.json": "6962c35b370f41e27b3c9d305f88dadb469e3eb9071accb6ce8e3f5a0fa1d8be",
    "teams/quantity_hold/Rules.json": "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    "relay128/ideas/Sales.csv": "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f",
    "relay128/ideas/Reviews.csv": "5dd30e39bbde5016ac1f39d1f66bd89f7f40b93840be47cfeda3f4bb1ab17726",
    "live33/ideas/Sales.csv": "8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9",
    "live33/ideas/Reviews.csv": "6a9d530ef185f7e793a5007279d0b2a74f4611bd6ac4d1be9db1640b11ccbfe0",
}


def require(ok, detail):
    if not ok:
        raise ValueError(f"Freed ZEC decision withheld: {detail}")


def text(path, digest=None):
    with (LAB / path).open("rb") as stream:
        raw = stream.read(3_000_000)
    require(len(raw) < 3_000_000 and sha256(raw).hexdigest() == (digest or LOCKS[path]), path)
    return raw.decode("utf-8-sig")


def rows(path, digest=None):
    return csv.DictReader(io.StringIO(text(path, digest), newline=""), strict=True)


def stamp(offset):
    return (CLOCK + offset * HOUR).strftime("%Y-%m-%dT%H:%MZ")


def evidence():
    text("live33/challenge/next/Scope.md")
    ready = json.loads(text("live33/dataset/Ready.json"))
    require(ready["status"] == "READY_FOR_OFFLINE_DIAGNOSTIC_ONLY" and
            not any(ready[f] for f in ("invalid", "missing", "source_intersection",
                                       "diagonal_olc_disagreements")), "frozen coverage")
    schedule = {(r["feed"], r["decision"]): (r["symbol"], r["hours"])
                for r in rows(ready["signal_source"], ready["signal_sha256"])
                if OMIT <= r["decision"] <= NEXT}
    appointments = {OMIT: ("ZEC", "72"), FREE: ("ZEC", "72"), NEXT: ("ZEC", "24")}
    for feed, hour in product(FEEDS, range(-6, 73, 6)):
        require(schedule[feed, stamp(hour)] == appointments.get(stamp(hour), ("", "")),
                ("calendar", feed, stamp(hour)))
    book, history = {}, defaultdict(list)
    for prefix in ("relay128/ideas/", "live33/ideas/"):
        for r in rows(prefix + "Reviews.csv"):
            if r["window"] != "full" or r["decision"] not in appointments:
                continue
            key = r.get("feed", r.get("signal")), r.get("feed", r.get("execution")), r["micro"]
            loc = key, r["decision"]
            require(loc not in book and key in KEYS and r["symbol"] == "ZEC", loc)
            book[loc] = r["status"]
        for r in rows(prefix + "Sales.csv"):
            # No proceeds or decisions from the omitted sale or any later sale
            # enter the freed order budget.
            if r["window"] != "full" or r["decision"] >= OMIT:
                continue
            key = r.get("feed", r.get("signal")), r.get("feed", r.get("execution")), r["micro"]
            require(r["exit"] < OMIT and key in KEYS, ("earlier unsettled purchase", key))
            history[key].append(r)
    balances = {}
    for key in KEYS:
        require([book[key, t] for t in (OMIT, FREE, NEXT)] == ["bought", "busy", "bought"], key)
        settled = D(8) + sum(D(r["credit"]) - D(r["debit"]) for r in history[key])
        require(settled == D(history[key][-1]["settled"]), ("prior cash", key))
        balances[key] = settled
    offsets = {stamp(i): i for i in [-1, *range(1, 74)]}
    bars = {feed: {} for feed in FEEDS}
    for source, pin in ready["source_sha256"].items():
        for r in rows(source, pin):
            if r["symbol"] != "ZEC" or r["hour"] not in offsets:
                continue
            feed, i = r["feed"], offsets[r["hour"]]
            require(i not in bars[feed], ("duplicate hour", feed, i))
            bar = {name: D(r[name]) for name in ("open", "low", "close")}
            require(all(x.is_finite() for x in bar.values()) and
                    0 < bar["low"] <= min(bar["open"], bar["close"]), ("invalid hour", feed, i))
            bars[feed][i] = bar
    require(all(group.keys() == set(offsets.values()) for group in bars.values()), "incomplete hours")
    rules = {k: D(v) for k, v in json.loads(text("teams/quantity_hold/Rules.json"))["ZEC"].items()}
    return balances, book, bars, rules


def predict(bar, rules, cap, fee):
    tick, step = rules["tick"], rules["step"]

    def adjusted(raw, buy=False):
        scaled = raw * (UP if buy else DOWN) / tick
        return tick * scaled.to_integral_value(rounding=ROUND_CEILING if buy else ROUND_FLOOR)

    def valid(q, price):
        return (rules["minimum"] <= q <= rules["maximum"] and q % step == 0 and
                max(rules["min_funds"], rules["quote_min"]) <= q * price <= rules["quote_max"])

    def fit(raw, stage):
        px = adjusted(raw, True)
        # Select the largest affordable integer lot, including both buy charges.
        qty = step * ((cap - fee) // (px * UP * step))
        debit = qty * px * UP + fee
        require(D("0.42") <= qty * px < debit <= cap < debit + step * px * UP and
                valid(qty, px) and valid(qty, adjusted(px * D("0.85"))), stage)
        return qty, px, debit

    prior_units, _, _ = fit(bar[-1]["close"], "prior-close refusal")
    units, buy, debit = fit(bar[1]["open"], "opening refusal")
    trigger = buy * D("0.85")
    trough = None
    for i in range(1, 73):
        low = bar[i]["low"]
        trough = low if trough is None else min(trough, low)
        if low <= trigger:
            reason, raw = "stop", min(trigger, bar[i]["open"])
            break
        require(valid(units, adjusted(bar[i]["close"])), ("invalid mark", i))
    else:
        i, reason, raw = 73, "time", bar[73]["open"]
    sell = adjusted(raw)
    require(valid(units, sell), "unmatched sale")
    credit = units * sell * DOWN - fee
    return dict(decision=FREE, symbol="ZEC", hours=72, entry=stamp(1), exit=stamp(i), reason=reason,
                cap=str(cap), prior_units=str(prior_units), units=str(units), buy=str(buy),
                debit=str(debit), trigger=str(trigger), lowest_low=str(trough), sell=str(sell),
                credit=str(credit), net=str(credit - debit), next_decision=NEXT, next_busy=stamp(i) >= NEXT)


def verify():
    with localcontext() as ctx:
        ctx.prec = 50
        balances, book, bars, rules = evidence()
        cached, out = {}, []
        for key in KEYS:
            signal, execution, micro = key
            cash = balances[key]
            cap = min(D("0.62"), cash / 10)
            appointment = execution, micro, cap
            if appointment not in cached:
                cached[appointment] = predict(bars[execution], rules, cap, D(micro) / 1_000_000)
            result = cached[appointment]
            require(result["reason"] == "time" and result["next_busy"] and result["exit"] == stamp(73),
                    ("changed boundary", key))
            out.append(dict(window="full", signal=signal, execution=execution, micro=micro,
                            prior_cash=str(cash), settled=str(cash + D(result["net"])),
                            original_next_status=book[key, NEXT], **result))
        require(len(out) == 8 and len(cached) == 4, "unexpected account or lot count")
        return out


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
