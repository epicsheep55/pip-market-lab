"""PIP-470. Synthetic counterexamples to incorrect crossed-account bookkeeping.

No archived inputs or prices. An erroneous source, boundary, debit, or cached
result fails the check before any historic comparison may be interpreted.
"""

from collections import Counter
from fractions import Fraction as F
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent.parent
K, B, SYMBOL = "kucoin", "binance", "XRP"
D = 48000                      # arbitrary synthetic hour, divisible by six
RULE = {k: F(v) for k, v in dict(
    minimum=".1", maximum="100", step=".0001", tick=".00001",
    quote_min=".1", quote_max="100", min_funds=".1",
).items()}
TRIGGER = F(".85085")          # 85% of a $1 open after 0.1% adverse adjustment


def bar(opening="1", low=None, close=None):
    return dict(open=F(opening), low=F(opening if low is None else low),
                close=F(opening if close is None else close))


def verify():
    account = runpy.run_path(str(ROOT / "replay.py"))["account"]
    count = Counter()

    def run(label, choices=None, *, signal=K, execution=B, fee=0,
            start=0, end=96, changes=None):
        # One feed may be invalid while the other is perfectly tradable.
        # Labels are execution-source and hour relative to the first review.
        schedule = {D + d: ("", 0) for d in range(start, end, 6)}
        for d, hold in ({0: 24} if choices is None else choices).items():
            assert D + d in schedule
            schedule[D + d] = SYMBOL, hold
        tape = {(f, SYMBOL, D + h): bar()
                for f in (K, B) for h in range(start - 1, end)}
        for (f, h), row in (changes or {}).items():
            key = f, SYMBOL, D + h
            if row is None:
                del tape[key]
            else:
                tape[key] = dict(row)
        summary, reviews, sales = account(
            D + start, D + end, signal, execution, fee, schedule, tape,
            {SYMBOL: dict(RULE)},
        )
        states = {r["decision"] - D: r["status"] for r in reviews}
        if summary["cash"] is not None:
            assert not summary["missing"] and not summary["unresolved"], label
            assert summary["outstanding_debit"] == 0, label
            assert list(states) == list(range(start, end, 6)), label
            assert len(reviews) == len(states), label
            assert [d for d, state in states.items() if state == "bought"] == [
                s["decision"] - D for s in sales
            ], label
            assert summary["cash"] == F(8) + sum(t["net"] for t in sales), label
        count[label] += 1
        return summary, states, sales

    def one(case, hold, reason, exit_hour, price, fee=0):
        summary, states, sales = case
        assert summary["cash"] is not None and states[0] == "bought"
        (trade,) = sales
        # Constants from a $1 open, 0.0001 lot, 0.00001 tick, 62-cent cap.
        # Neither the calculation nor the expected sell uses a replay helper.
        units = F(".6187") if fee == 0 else F(".6185")
        charge = F(fee, 1_000_000)
        debit = units * F("1.001") ** 2 + charge
        credit = units * F(price) * F(".999") - charge
        assert trade["entry"] == D + 1 and trade["exit"] == D + exit_hour
        assert exit_hour <= hold + 1 and trade["reason"] == reason
        assert trade["units"] == units and trade["buy"] == F("1.001")
        assert trade["sell"] == F(price)
        assert trade["debit"] == debit and trade["credit"] == credit
        assert trade["net"] == credit - debit
        assert summary["cash"] == 8 + credit - debit
        return trade

    for signal, execution in ((K, B), (B, K)):
        for hour, refusal in ((-1, "close"), (1, "open")):
            # A $10 open or prior close cannot fit the 0.1-unit minimum.
            bad = {(execution, hour): bar("10")}
            summary, states, sales = run("execution_refusal", signal=signal,
                                         execution=execution, changes=bad)
            assert states[0] == refusal and summary["cash"] == 8 and not sales
            poison = {(signal, hour): bar("10")}
            one(run("irrelevant_signal_price", signal=signal, execution=execution,
                    changes=poison), 24, "time", 25, ".999")
        one(run("irrelevant_signal_stop", signal=signal, execution=execution,
                changes={(signal, 12): bar(".8"), (signal, 25): bar("2")}),
            24, "time", 25, ".999")

    for hold in (24, 72):
        choices = {0: hold}
        for fee in (0, 200):
            for h in (1, hold):
                # Equality must count even in the very first and last stop hour.
                changes = {(B, h): bar("1", TRIGGER)}
                one(run("touch", choices, fee=fee, changes=changes),
                    hold, "stop", h, ".84999", fee)
            changes = {(B, 2): bar(".8", ".79"), (B, 3): bar(".7")}
            one(run("gap", choices, fee=fee, changes=changes),
                hold, "stop", 2, ".7992", fee)
            changes = {(B, hold): bar("1", TRIGGER + F(1, 10**15)),
                       (B, hold + 1): bar("1.1", ".70", ".75")}
            one(run("expiry_low", choices, fee=fee, changes=changes),
                hold, "time", hold + 1, "1.0989", fee)
        # A known early stop cannot be used to admit a trade too late to expire.
        summary, states, sales = run("exclusive_end", choices, end=hold + 1,
                                     changes={(B, 2): bar(".8")})
        assert states[0] == "late" and not sales and summary["cash"] == 8
        one(run("last_valid_expiry", choices, end=hold + 2),
            hold, "time", hold + 1, ".999")

    # Missing prior close or opening precedes debit. Missing interim marks or
    # an absent exit cannot turn an already funded order back into cash.
    for hour in (-1, 1, 2, 24, 25):
        summary, states, sales = run("absent_hour", changes={(B, hour): None})
        assert summary["cash"] is None and not sales
        assert summary["missing"] or summary["unresolved"]
        debit = F(".6187") * F("1.001") ** 2 if hour > 1 else F(0)
        assert summary["outstanding_debit"] == debit
        assert summary["remaining_cash"] == 8 - debit
        if hour > 1:
            assert summary["unresolved"] and states[0] == "unresolved"
        else:
            assert states[0] == "missing"

    # The first stop is exactly on the next review. A blank stays blank, and
    # a fresh restart on that same clock cannot inherit the original position.
    altered = {(B, 6): bar("1", TRIGGER)}
    full, states, sales = run("occupied_through_exit", {0: 72, 6: 24, 12: 24},
                              changes=altered)
    assert [states[i] for i in (0, 6, 12, 18)] == ["bought", "busy", "bought", "blank"]
    assert [t["exit"] - D for t in sales] == [6, 37]
    reset, states, sales = run("restart", {6: 24, 12: 24}, start=6, changes=altered)
    assert states[6] == "bought" and states[12] == "busy" and len(sales) == 1
    assert sales[0]["entry"] == D + 7 and sales[0]["exit"] == D + 31
    assert full["cash"] < reset["cash"] == 8 + sales[0]["net"]

    # Identical decision, symbol and fee are insufficient as a sale cache key.
    # Hold changes with the signal. Execution changes the price, even with
    # the same signal. Reusing either earlier credit would fail these checks.
    tape = {(K, 25): bar("1.1"), (B, 25): bar("1.2"), (B, 73): bar(".9")}
    same = one(run("identity", signal=K, execution=K, changes=tape),
               24, "time", 25, "1.0989")
    cross = one(run("identity", signal=K, execution=B, changes=tape),
                24, "time", 25, "1.1988")
    long = one(run("identity", {0: 72}, signal=B, execution=B, changes=tape),
               72, "time", 73, ".8991")
    assert len({same["credit"], cross["credit"], long["credit"]}) == 3
    return {"synthetic_accounts": sum(count.values()), "cases": dict(count),
            "distinct_credits_for_one_decision": 3, "historical_prices_used": 0}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
