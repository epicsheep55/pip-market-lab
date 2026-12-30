"""PIP-287 follow-up. Omit company-years and reconcile all 126-month holding histories."""
import sys
import datetime as dt
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import HOME, CHARGES, check, output, sha, prices_and_roster
from replicate import replay, selection
from match import validate


def lock():
    validate()
    check(sha(HOME/"Match.json") == "3146f77269c983a5790a4d7ec589ebf1fefe69a0cbc2adf4b3ebb39023df82e3", "comparison")
    check(sha(HOME.parent/"Challenge.md") == "9dbc0ee533193b423f884b925ff0ecb36a8f20ad5e13fde5832f4d580797e097", "plan")
    return dict(protocol=sha(HOME.parent/"Challenge.md"), review=sha(HOME/"Match.json"),
                code=sha(HOME/"challenge.py"), original=sha(HOME/"Seal.json"))


def holdings(ledger, key, plan, end):
    closed = []
    active = {}
    for day, symbol, value, side in ledger.trades:
        if symbol not in active:
            check(side == "buy", "holding with no purchase")
            active[symbol] = dict(strategy=key, cost=ledger.level, ticker=symbol, entered=day,
                                  buys=0, sales=0, spent=0., received=0., fees=0.)
        row = active[symbol]
        fee = 1. + ledger.rate * value
        row["fees"] += fee
        if side == "buy":
            row["buys"] += 1
            row["spent"] += value + fee
        else:
            row["sales"] += 1
            row["received"] += value - fee
            if symbol not in plan[int(day[:4])] or day == end:
                row["exited"] = day
                row["net"] = row["received"] - row["spent"]
                closed.append(active.pop(symbol))
    check(not active and len(closed) == ledger.account()["closures"], "holding count")
    check(abs(sum(r["net"] for r in closed) - ledger.account()["net"]) < 1.e-5, "profit")
    return closed


def run(seal):
    prices, names, groups, _ = prices_and_roster()
    plans, _, _, _ = selection(prices, names, groups)
    outputs, closes, months, periods = [], [], [], []
    for key, plan in plans.items():
        for cost in CHARGES:
            full = replay(prices, groups, key, plan, cost, 0, 126)
            lots = holdings(full, key, plan, "2026-06-30")
            closes.extend(lots)
            if key in ("first", "named"):
                symbol = max(lots, key=lambda x: x["net"])["ticker"]
                reduced = {y: {s:w for s,w in weights.items() if s != symbol} for y, weights in plan.items()}
                test = replay(prices, groups, key, reduced, cost, 0, 126)
                outputs.append(dict(strategy=key, cost=cost, start="2016-01", months=126,
                                    removed=symbol, baseline=full.money, cash=test.money))
            if key not in ("drift", "resize"):
                continue
            for i in (0, 110):
                label = groups[13+i][0][:7]
                y = int(label[:4])
                base = replay(prices, groups, key, plan, cost, i, 16)
                months.extend(dict(strategy=key, cost=cost, start=label, **r) for r in base.rows)
                periods.extend(dict(start=label, **r) for r in holdings(base, key, plan, groups[13+i+15][-1]))
                for year in (y, y+1):
                    for symbol in plan[year]:
                        reduced = {t:weights.copy() for t, weights in plan.items()}
                        check(reduced[year].pop(symbol) == .2, "slot")
                        test = replay(prices, groups, key, reduced, cost, i, 16)
                        outputs.append(dict(strategy=key, cost=cost, start=label, months=16, removed=f"{year}:{symbol}",
                                            baseline=base.money, cash=test.money))
    check(len(closes) == 828 and len(months) == 128 and len(outputs) == 84, "scope")
    results = dict(Challenge=outputs, AllHoldings=closes, FocusMonths=months, FocusHoldings=periods)
    receipt = dict(seal=seal, rows={k:len(v) for k,v in results.items()},
                   files={k:output(k+".csv", v) for k,v in results.items()})
    print(receipt["rows"], output("Challenge.json", receipt))


if __name__ == "__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12),
          "requires Python 3.12 -B -I -S")
    if sys.argv[1:] == ["seal"]:
        check(not (HOME/"ChallengeSeal.json").exists() and not (HOME/"Challenge.csv").exists(), "existing receipt")
        print(output("ChallengeSeal.json", dict(time=dt.datetime.now(dt.timezone.utc).isoformat(), files=lock())))
    elif len(sys.argv) == 3 and sys.argv[1] == "score":
        check(sha(HOME/"ChallengeSeal.json") == sys.argv[2] and
              json.loads((HOME/"ChallengeSeal.json").read_bytes())["files"] == lock(), "changed")
        run(sys.argv[2])
    else:
        raise SystemExit("seal, or score with seal digest")
