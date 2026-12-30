"""Exact rational replay of decimal inputs. No previous simulation is imported."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction as F
from hashlib import sha256
import csv
import io
import itertools
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
LAB_SEAL = "3a882ce4341ff80c5b19c8712c6551148de4b01f5310f79fe74483f103902a42"
PLAN_SEAL = "d7460d9844e791ff275ed8ee53f129996a8f764cce2e340f67eb92aa77a32a55"
ASSETS = ("SPY", "QQQ", "BTC", "ETH")
WEIGHTS = dict(zip(ASSETS, (40, 40, 10, 10)))
POLICIES = ("Guard", "Monthly", "Lock", "Stop", "Hold", "Cash")
PENNY = F(1, 100)
DAY = timedelta(days=1)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked(path, seal):
    payload = path.read_bytes()
    require(sha256(payload).hexdigest() == seal, path.name)
    return payload


def fmt(value, digits=2):
    """Round an exact rational once, to the nearest even grid point."""
    scale = 10**digits
    n = round(F(value)*scale)
    whole, part = divmod(abs(n), scale)
    return ("-" if n < 0 else "") + f"{whole}.{part:0{digits}d}"


def archive():
    checked(HERE.parent / "Plan.md", PLAN_SEAL)
    source = LAB / "teams/adaptive_cross/Sources.json"
    manifest = json.loads(checked(source, LAB_SEAL))["inputs"]
    tables = {}
    for name, seal in manifest.items():
        path = (source.parent / name).resolve()
        raw = checked(path, seal)
        if path.suffix == ".csv":
            tables[path.relative_to(LAB).as_posix()] = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    us = defaultdict(list)
    prices = {s: {} for s in ASSETS}
    for line in tables["multi_asset/Adjusted.csv"]:
        if not "2020-01" <= line["Date"][:7] <= "2026-06":
            continue
        session = date.fromisoformat(line["Date"])
        seq = us[line["Date"][:7]]
        require(session.weekday() < 5 and (not seq or seq[-1] < session), "fund calendar")
        seq.append(session)
        for name in ASSETS[:2]:
            price = F(line[name])
            require(price > 0, "nonpositive equity")
            prices[name][session] = (price, price)
    support = {}
    for name in ASSETS[2:]:
        rows = tables[f"three_places/prices/{name}.csv"]
        size = tables[f"three_places/support/{name}.csv"]
        previous = date(2019, 10, 31)
        for line, volume in zip(rows, size, strict=True):
            d = date.fromisoformat(line["date"])
            if d > date(2026, 6, 30):
                break
            require(d == previous + DAY, "coin series gap")
            previous = d
            start = (d - date(1970, 1, 1)).days * 86400000
            require(start == int(volume["open_ms"]) and start+86399999 == int(volume["close_ms"]), "coin date")
            open_, low, high, close = (F(line[k]) for k in ("open", "low", "high", "close"))
            require(0 < low <= min(open_, close) <= max(open_, close) <= high, "coin range")
            units = F(volume["volume"])
            require(units > 0 and int(volume["trades"]) > 0, "trade support")
            prices[name][d] = (open_, close)
            support[name, d] = units
        require(previous == date(2026, 6, 30), "last day")
    expected = [f"{2020+i//12}-{i%12+1:02d}" for i in range(78)]
    require(list(us) == expected, "missing month")
    periods = []
    for label, dates in us.items():
        require(len(dates) > 5, "session count")
        fifth, last = dates[4], dates[-1]
        end = last.replace(day=monthrange(last.year, last.month)[1])
        require(fifth+DAY < last <= end, "trade sequence")
        periods.append((label, fifth, last, end))
    return periods, prices, support


def terms(asset, cost):
    is_fund = asset in ASSETS[:2]
    rate = (5 if is_fund else 20) if cost == "Base" else (20 if is_fund else 50)
    return int(is_fund), F(rate, 10000)


def order(units, px, cost, asset, support, volume_day):
    require(units > 0 and px > 0, "missing order")
    gross = px*units
    fixed, rate = terms(asset, cost)
    if not fixed:
        require(gross >= 5 and support[asset, volume_day] >= 100*units, "unsupported coin leg")
    return gross, fixed + rate*gross


def settle(start, balance, core, peak, policy):
    new_peak = max(peak, balance)
    reserve = F(0)
    if policy in ("Guard", "Lock"):
        # New peak and original capital determine the entire cumulative floor.
        reserve = ((new_peak-start)*50 // 1) * PENNY
    require(core <= reserve <= balance, "reserve conservation")
    retired = policy in ("Guard", "Stop") and 5*balance <= 4*new_peak
    return reserve, new_peak, retired


def period_metrics(changes):
    loss = min(changes, key=lambda item: item[1])
    return {"months": len(changes), "net": fmt(sum(x for _, x in changes)),
            "average": fmt(sum(x for _, x in changes)/len(changes)),
            "losing": sum(x < 0 for _, x in changes), "hits": sum(x >= 4000 for _, x in changes),
            "worst_month": loss[0], "worst_change": fmt(loss[1])}


def account(tape, start, budget, cost, policy):
    periods, prices, support = tape
    months = [p for p in periods if p[0] >= start]
    opening = previous = peak = cash = F(budget)
    core = fees = drawdown = proceeds = debited = F(0)
    bought = sold = refused = 0
    positions, changes, trace = {}, [], []
    retirement = None
    for i, (label, fifth, last, end) in enumerate(months):
        realized = policy != "Hold" or i == len(months)-1
        basis = cash-core
        if policy != "Cash" and retirement is None and (policy != "Hold" or i == 0):
            require(not positions, "prior assets unsold")
            for asset in ASSETS:
                # Allocation fixed before any debit. No recycling of unused capacity.
                amount = (basis * WEIGHTS[asset] // 1) * PENNY
                if amount < 10:
                    refused += 1
                    continue
                fixed, rate = terms(asset, cost)
                px = prices[asset][fifth][1] if fixed else prices[asset][fifth+DAY][0]
                lots = (amount - fixed)*10**8 // (px*(1+rate))
                units = F(lots, 10**8)
                gross, fee = order(units, px, cost, asset, support, fifth-DAY)
                debit = gross + fee
                require(debit <= amount <= cash-core and debit + px*(1+rate)/10**8 > amount,
                        "budget breach or nonmaximal quantity")
                cash -= debit
                debited += debit
                fees += fee
                positions[asset] = units
                bought += 1
        liquidation = charges = F(0)
        for asset, qty in positions.items():
            settlement_day = last if asset in ASSETS[:2] else end
            px = prices[asset][settlement_day][1]
            gross, fee = order(qty, px, cost, asset, support, end-DAY)
            require(gross > fee, "unpriced or nonpositive sale")
            liquidation += gross-fee
            charges += fee
        value = cash + liquidation
        if realized:
            cash = value
            sold += len(positions)
            fees += charges
            proceeds += liquidation
            positions.clear()
            core, peak, stop = settle(opening, value, core, peak, policy)
            if stop and retirement is None:
                retirement = label
        else:
            peak = max(peak, value)
        require(cash == opening + proceeds - debited and 0 <= core <= cash, "cash mismatch")
        changes.append((label, value-previous))
        previous = value
        drawdown = max(drawdown, 1-value/peak)
        trace.append([label, fmt(value), fmt(core), fmt(cash-core), fmt(fees), bought, sold])
    require(not positions and bought == sold and cash == opening+sum(x for _, x in changes), "open result")
    years = sorted({k[:4] for k, _ in changes})
    return {"start": start, "budget_usd": budget, "cost": cost, "policy": policy,
            "end_usd": fmt(cash), "core_usd": fmt(core), "free_usd": fmt(cash-core), "fees_usd": fmt(fees),
            "net_sales_usd": fmt(proceeds), "buy_debits_usd": fmt(debited),
            "simulated_buys": bought, "simulated_sales": sold, "unmet": refused,
            "stop_month": retirement, "drawdown_pct": fmt(drawdown*100, 4),
            "all": period_metrics(changes), "first12": period_metrics(changes[:12]),
            "later": period_metrics(changes[12:]),
            "years": {year: period_metrics([r for r in changes if r[0][:4] == year]) for year in years},
            "ledger": trace}


def reconstruct():
    tape = archive()
    cases = [account(tape, *k) for k in itertools.product(("2020-01", "2024-01"), (8, 40000),
                                                           ("Base", "Stress"), POLICIES)]
    return {"research_only": True, "orders": 0, "plan": PLAN_SEAL, "cases": cases,
            "columns": ["month", "liquidation", "core", "available_cash", "paid_fees", "buys", "sales"]}


if __name__ == "__main__":
    print(json.dumps(reconstruct(), sort_keys=True))
