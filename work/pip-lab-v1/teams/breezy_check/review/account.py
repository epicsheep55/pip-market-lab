"""PIP-154 independent, hour-by-hour accounting from review/signals.json."""
from collections import Counter
from pathlib import Path
import json
from math import floor
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from reproduce import HOUR, PERIOD, START, END, utc, get_prices, digest, save_json, Bar

VALID = utc("2025-08-01")
LATER = utc("2026-02-01")
WINDOWS = {"full": (START, END), "explore": (START, VALID),
           "validation": (VALID, LATER), "later": (LATER, END)}
CHARGES = {"standard": (20, 3100), "stress": (50, 6200)}
INITIAL = 8_000_000


def ticket(balance, fixed):
    capacity = min(820000, balance // 10) - 2*fixed
    order = min(620000, capacity - capacity % 10000)
    return order if order >= 420000 else 0


def credit(units, ratio, costs):
    bp, fee = costs
    factor = ((10000-bp)/10000)**2
    return floor(units * factor * ratio) - fee


def hold(bars, at, final, amount, costs):
    if any(t not in bars for t in range(at, final+1, HOUR)):
        return None
    ratio = bars[final].open / bars[at].open
    return credit(amount, ratio, costs) - amount - costs[1]


def simulate(data, signals, begin, end, costs):
    """An hourly event loop. Orders at opens precede stop observations in that hour."""
    fee = costs[1]
    close_at = end - HOUR
    cash = high = INITIAL
    draw = 0
    intent = asset = None
    exit_due = False
    halted = None
    audit = Counter()
    sales = []
    first = None
    for t in range(begin, end, HOUR):
        if intent:
            d, ticker, amount, score = intent
            intent = None
            assert t == d + HOUR and not asset and amount + 2*fee <= cash // 10
            if t not in data[ticker]:
                audit["unfilled"] += 1
                continue
            asset, at, paid = ticker, t, data[ticker][t].open
            debit = amount + fee
            cash -= debit
            audit["purchases"] += 1
            if first is None:
                first = (asset, at, amount)
        if t % PERIOD == 0:
            audit["reviews"] += 1
            frame = signals[t]
            winners = [s for s, v in frame.items() if v[1]]
            assert len(winners) <= 1
            audit["positive_picks"] += bool(winners)
            if asset:
                audit["blocked"] += bool(winners)
                if frame[asset][0] is None:
                    halted = ["held_signal", asset, t]
                    break
                exit_due = frame[asset][0] <= 0
            elif winners and t+HOUR < close_at:
                size = ticket(cash, fee)
                if size:
                    name = winners[0]
                    intent = t, name, size, frame[name][0]
                else:
                    audit["too_small"] += 1
        if asset:
            bar = data[asset].get(t)
            if bar is None:
                halted = ["held_quote", asset, t]
                break
            if t == close_at or (exit_due and t % PERIOD == HOUR):
                ratio = bar.open / paid
                cause = "boundary" if t == close_at else "trend"
            elif bar.low <= 0.85 * paid:
                ratio = min(0.85, bar.open / paid)
                cause = "stop"
            else:
                continue
            proceeds = credit(amount, ratio, costs)
            cash += proceeds
            high = max(high, cash)
            draw = max(draw, high-cash)
            sales.append(dict(decision=d, symbol=asset, entry=at, sale=t, reason=cause,
                              score=score, stake=amount, buy_debit=debit, sale_credit=proceeds,
                              gross_pnl=floor(amount * ratio)-amount, net_pnl=proceeds-debit,
                              cash=cash))
            asset = None
            exit_due = False
    assert bool(asset) == bool(halted)
    ledger = [r["net_pnl"] for r in sales]
    settled = sum(ledger)
    assert cash == INITIAL + settled - (debit if asset else 0)
    controls = {s: hold(bars, begin+HOUR, close_at, 620000, costs) for s, bars in data.items()}
    controls["first"] = hold(data[first[0]], first[1], close_at, first[2], costs) if first else None
    bounds = sum(r["reason"] == "boundary" for r in sales)
    stats = dict(sales=len(ledger), net=settled if halted is None else None, cash=cash,
                 without_best=settled-max(ledger) if len(ledger) > 1 else None,
                 gross=sum(r["gross_pnl"] for r in sales), draw=draw, controls=controls,
                 wins=sum(v > 0 for v in ledger), stops=sum(r["reason"] == "stop" for r in sales),
                 boundaries=bounds, ordinary_or_stop=len(ledger)-bounds, halted=halted, audit=dict(audit),
                 gate_100=len(ledger)-bounds >= 100, closed_net=settled,
                 total_credit=sum(r["sale_credit"] for r in sales),
                 total_debit=sum(r["buy_debit"] for r in sales))
    return stats, sales


def synthetic_execution():
    def run(changes=None, next_score=0):
        bars = {h*HOUR: Bar(100, 101, 99, 100) for h in range(12)}
        for h, value in (changes or {}).items():
            if value is None:
                del bars[h*HOUR]
            else:
                bars[h*HOUR] = value
        choices = {0: {"BTC": (4, True)}, PERIOD: {"BTC": (next_score, False)},
                   PERIOD*2: {"BTC": (1, False)}}
        return simulate({"BTC": bars}, choices, 0, 12*HOUR, CHARGES["standard"])

    ordinary, sold = run({5: Bar(101, 101, 20, 90)})
    late, forced = run(next_score=1)
    stop, stopped = run({1: Bar(100, 100, 85, 90)})
    gap, worse = run({4: Bar(70, 80, 65, 72)})
    absent, _ = run({1: None})
    held, _ = run({2: None})
    exiting, _ = run({5: None})
    no_signal, _ = run(next_score=None)
    checks = {
        "buy_and_sell_wait_one_hour": sold[0]["entry"] == HOUR and sold[0]["sale"] == 5*HOUR,
        "ignore_sale_hour_low": sold[0]["reason"] == "trend" and sold[0]["gross_pnl"] == 6200,
        "boundary_excluded": late["ordinary_or_stop"] == 0 and forced[0]["sale"] == 11*HOUR,
        "stop_equality_at_entry": stop["stops"] == 1 and stopped[0]["sale"] == HOUR,
        "stop_worse_gap": gap["stops"] == 1 and worse[0]["gross_pnl"] == -186000,
        "missing_buy": absent["cash"] == INITIAL and absent["audit"]["unfilled"] == 1,
        "missing_held_hour": held["cash"] == INITIAL-623100 and held["net"] is None,
        "missing_sale": exiting["net"] is None and exiting["controls"]["BTC"] is None,
        "missing_decision": no_signal["halted"][0] == "held_signal" and no_signal["net"] is None,
        "ticket_cap": ticket(8_000_000, 6200) == 620000,
        "ticket_minimum": ticket(4_262_000, 3100) == 420000 and ticket(4_261_999, 3100) == 0,
        "two_fees_and_floor": credit(620000, 1, (20, 3100)) == 614422,
    }
    assert all(checks.values()), checks
    return checks


def main():
    provenance = json.loads((BASE / "source_checks.json").read_bytes())
    assert digest((BASE / "reproduce.py").read_bytes()) == provenance["script_sha256"]
    raw = (BASE / "signals.json").read_bytes()
    assert digest(raw) == provenance["independent_calendar_sha256"]
    prices, counts = get_prices()
    assert counts == provenance["sources"]
    signals = {}
    for row in json.loads(raw):
        key, coin = row[:2]
        signals.setdefault(key, {})[coin] = (row[6], bool(row[10]))
    ledger, summary = [], []
    checks = synthetic_execution()
    for window, (begin, end) in WINDOWS.items():
        for label, charges in CHARGES.items():
            outcome, trades = simulate(prices, signals, begin, end, charges)
            assert all(a["sale"] < b["decision"] for a, b in zip(trades, trades[1:]))
            assert all(r["entry"] == r["decision"]+HOUR and r["sale"] < end for r in trades)
            tag = {"window": window, "case": label}
            ledger.extend(tag | r for r in trades)
            summary.append(tag | outcome)
            print(window, label, outcome)
    saved = {
        "script_sha256": digest(Path(__file__).read_bytes()),
        "source_check_sha256": digest((BASE / "source_checks.json").read_bytes()),
        "sales_sha256": save_json("sales.json", ledger, compact=True),
        "execution_tests": checks,
        "paths": summary,
    }
    print("Independent receipt", save_json("account_checks.json", saved))


if __name__ == "__main__":
    main()
