"""LM-US-02 first-observed crossing. No access to the other implementation."""
from pathlib import Path
import sys
from datetime import datetime, timezone
import json
from itertools import product
from decimal import Decimal as D
from statistics import median

LOCAL = Path(__file__).resolve().parent
sys.path.insert(0, str(LOCAL.parent))
from rebuild import read_checked, prices, PRICE, spend, forced, file_hash, lock, P, T, EPS, signature


OPTIONS = ("Gain", "160000", "480000", "960000", "1200000", "1600000")
RULES = ("Equity", "Reserve", "Balanced", "NoEquity")
STARTS = range(1928, 1955)


def triggers(start, entry, returns, policies=OPTIONS):
    past, current = P, entry
    signals = {}
    for year in range(start, start + 50):
        current *= returns[year]
        for signal in policies:
            if signal in signals:
                continue
            criterion = current - past >= T - EPS if signal == "Gain" else current >= D(signal) - EPS
            if criterion:
                signals[signal] = (year + 1, current)
        if len(signals) == len(policies):
            break
        past = current
    return signals, current


def checks():
    data = {k:D(1) for k in range(50)}
    data[0] = D("2.2")
    data[49] = D("2")
    result, last = triggers(0, P, data)
    assert result["Gain"] == (1, D("88000"))
    assert result["160000"] == (50, D("176000"))
    assert len(result) == 2 and last == D("176000")
    assert triggers(0, P-1, data)[0]["Gain"][0] == 50
    assert triggers(0, P, {k:D(1) for k in range(50)})[0] == {}
    assert triggers(0, P, {0:D(4)}, ("160000",)) == ({"160000": (1, D(160000))}, D(160000))


def evaluate():
    observations, _ = read_checked()
    attempts, matched = [], {}
    for strategy, cost in product(RULES, PRICE):
        seed, growth = prices("Equity" if strategy == "Reserve" else strategy, PRICE.index(cost), observations)
        draw = prices(strategy, PRICE.index(cost), observations)[1]
        for start in STARTS:
            signals, _ = triggers(start, seed, growth)
            final = seed
            for year in range(start, start + 50):
                final *= growth[year]
            matched[strategy, cost, start] = spend(final, [draw[y] for y in range(start+50, start+70)])
            for signal in OPTIONS:
                initial = dict(strategy=strategy, cost=cost, start=start, signal=signal)
                if signal in signals:
                    first, opening = signals[signal]
                    assert 1 <= first-start <= 50 and first+19 <= 2023
                    active = [draw[y] for y in range(first, first + 20)]
                    result = spend(opening, active)
                    assert forced(opening, active, T) == (result["floor_kept"], result["capital_kept"])
                    attempts.append(dict(**initial, wait=first-start, first_spend=first, opening=opening,
                                         **{k:result[k] for k in ("full", "paid", "end", "floor_kept",
                                                                    "capital_kept", "every_year")}))
                else:
                    attempts.append(dict(**initial, wait=None, first_spend=None, opening=None, full=0,
                                         paid=0, end=None, floor_kept=0, capital_kept=0, every_year=0))
    assert len(attempts) == 1296
    return attempts, matched


def table(attempts, matched):
    output = []
    for strategy, cost, signal in product(RULES, PRICE, OPTIONS):
        rows = [r for r in attempts if (r["strategy"],r["cost"],r["signal"]) == (strategy,cost,signal)]
        assert len(rows) == len(STARTS)
        def comparison(predicate):
            triggered = {r["start"] for r in rows if predicate(r)}
            fixed = {start for start in STARTS if predicate(matched[strategy,cost,start])}
            return dict(triggered=len(triggered), wait50=len(fixed), both=len(triggered & fixed),
                        only_trigger=sorted(triggered-fixed), only_calendar=sorted(fixed-triggered),
                        neither=len(STARTS)-len(triggered|fixed))
        waiting = [r["wait"] for r in rows if r["wait"] is not None]
        success = [r["wait"] for r in rows if r["capital_kept"]]
        output.append(dict(strategy=strategy, cost=cost, signal=signal, n=len(rows), activated=len(waiting),
                           earliest=min(waiting, default=None), median_wait=median(waiting) if waiting else None,
                           latest=max(waiting, default=None), earliest_kept=min(success, default=None),
                           median_kept=median(success) if success else None, latest_kept=max(success, default=None),
                           paid=comparison(lambda r:r["full"]==20), floor=comparison(lambda r:r["floor_kept"]),
                           capital=comparison(lambda r:r["capital_kept"]), earned=sum(r["every_year"] for r in rows)))
    return output


def inputs():
    plan = LOCAL.parent.parent / "trigger" / "Plan.md"
    assert file_hash(plan) == "c986e95bf4e2a9476bd7e07b26a15a082ca9976800a2cf322d66d6f1153ff2d8"
    assert json.loads((LOCAL.parent / "Lock.json").read_text())["input_hashes"] == lock()
    return dict(calendar_lock=file_hash(LOCAL.parent / "Lock.json"), plan=file_hash(plan),
                code=file_hash(LOCAL / "activate.py"))


def save(name, payload):
    with (LOCAL / name).open("x", encoding="utf8") as stream:
        json.dump(dict(time_utc=datetime.now(timezone.utc).isoformat(), **payload), stream, indent=2)
        stream.write("\n")


def verify_inputs():
    assert json.loads((LOCAL / "Lock.json").read_text())["inputs"] == inputs()


def frozen_attempts():
    verify_inputs()
    attempts, matched = evaluate()
    assert json.loads((LOCAL / "Frozen.json").read_text())["signature"] == signature(attempts)
    assert json.loads((LOCAL / "Frozen.json").read_text())["results"] == table(attempts, matched)
    return attempts, matched


if __name__ == "__main__":
    checks()
    if sys.argv[1:] == ["lock"]:
        save("Lock.json", dict(inputs=inputs()))
    elif sys.argv[1:] == ["score"]:
        verify_inputs()
        attempts, matched = evaluate()
        result = table(attempts, matched)
        save("Frozen.json", dict(n=len(attempts), signature=signature(attempts), results=result))
        print(len(attempts), signature(attempts))
    elif sys.argv[1:] == ["verify"]:
        attempts, _ = frozen_attempts()
        print(len(attempts), signature(attempts))
    else:
        raise ValueError("choose lock, score or verify")
