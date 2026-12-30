"""Calendar fund comparison. Read permitted manually transcribed percentages on stdin."""
from decimal import Decimal as D, getcontext
from hashlib import sha256
from math import prod
from pathlib import Path
import json
import sys

getcontext().prec = 38
HOME = Path(__file__).resolve().parent
NAMES = ("SPMO", "MTUM", "IVV")
PRINCIPAL = D(40000)
PAY = D(4000)
FEES = {"free": (D(0), D(0)), "base": (D(1), D("0.0005")), "stress": (D(1), D("0.002"))}


def digest(data):
    return sha256(data).hexdigest()


def money(x):
    return float(x.quantize(D("0.01")))


def multiplier(percent):
    if not isinstance(percent, D) or not percent.is_finite() or percent <= -100:
        raise ValueError("Missing or invalid total return")
    return D(1) + percent / 100


def factors(series, count):
    if not isinstance(series, list) or len(series) != count:
        raise ValueError(f"Exactly {count} fixed calendar segments required")
    return list(map(multiplier, series))


def enter(cash, fee):
    fixed, rate = fee
    if cash <= fixed:
        raise ValueError("Insufficient budget")
    return (cash - fixed) / (1 + rate)


def sell(exposure, fee):
    fixed, rate = fee
    value = exposure * (1 - rate) - fixed
    if value < 0:
        raise ValueError("No fundable exit")
    return value


def net(growth, fee):
    return sell(enter(PRINCIPAL, fee) * growth, fee)


def gain_path(wealth, returns, fee):
    current = sell(wealth, fee)
    path = []
    for factor in returns:
        wealth *= factor
        after = sell(wealth, fee)
        path.append(after - current)
        current = after
    return path


def spending(returns, fee):
    fixed, rate = fee
    exposure = enter(PRINCIPAL, fee)
    count, low, miss = [], [], None
    for year, growth in enumerate(returns, 2016):
        exposure *= growth
        available = sell(exposure, fee)
        if year == 2020:
            savings = available
        if year >= 2020:
            low.append(available)
        if 2020 <= year <= 2024:
            months = min(12, max(0, int((available - PRINCIPAL - fixed) // PAY)))
            if months > 0:
                exposure -= (PAY * months + fixed) / (1 - rate)
                assert sell(exposure, fee) >= PRINCIPAL - D("1e-20")
                assert abs(sell(exposure, fee) - available + PAY * months + fixed) < D("1e-20")
            low.append(sell(exposure, fee))
            count.append(months)
            if miss is None and months < 12:
                miss = f"{year + 1}-{months + 1:02}"
    end = sell(exposure, fee)
    paid = sum(count) * PAY
    return dict(start=money(savings), funded_by_year=count, bills=sum(count),
                paid=money(paid), first_miss=miss, ending=money(end), low=money(min(low)),
                breached=min(low) < PRINCIPAL, net_investment=money(end + paid - PRINCIPAL),
                earned_after_saving=money(end + paid - savings), depleted_savings=money(savings - end))


def choice(annual, lag, count):
    if lag not in (1, 2):
        raise ValueError("A prior return is required")
    held = "SPMO"
    sequence = []
    for idx in range(count):
        if idx >= lag:
            scores = [annual[name][idx - lag] for name in NAMES[:2]]
            if scores[0] != scores[1]:
                held = NAMES[int(scores[1] > scores[0])]
        sequence.append(held)
    return sequence


def switch(annual, lag, fee, count):
    picks = choice(annual, lag, count)
    wealth = enter(PRINCIPAL, fee)
    no_turn_cost = wealth
    trades, tickets = [], D(0)
    for index, name in enumerate(picks):
        if index > 0 and name != picks[index - 1]:
            old = wealth
            wealth = enter(sell(wealth, fee), fee)
            trades.append(2016 + index)
            tickets += old - wealth
        factor = annual[name][index]
        wealth *= factor
        no_turn_cost *= factor
    out = sell(wealth, fee)
    return dict(switch_years=trades, switches=len(trades), out=money(out), fees_at_switch=money(tickets),
                compounded_switch_cost=money(sell(no_turn_cost, fee) - out),
                edge={name: money(out - net(prod(annual[name][:count]), fee)) for name in NAMES})


def reconciliation(data):
    full = factors(data["annual"], 10)
    results = {}
    for period, reported in zip((1, 5, 10), data["reported"], strict=True):
        window = full[-period:]
        actual = (prod(window) ** (D(1) / period) - 1) * 100
        if abs(actual - reported) > D("0.0101"):
            raise ValueError("Calendar compound disagrees with filed average")
        results[period] = round(float(actual - reported) * 100, 5)
    return results


def score(data, returns, fee):
    years, half = returns[:-1], returns[-1]
    monthly = factors(data["months"], 6)
    prefix = [PRINCIPAL] + [net(prod(years[:i]), fee) for i in range(1, 11)]
    top = years.index(max(years))
    bottom = years.index(min(years))
    losses = [2016 + i for i, factor in enumerate(years) if net(factor, fee) < PRINCIPAL]
    drops = [(x / max(prefix[:i + 1]) - 1) * 100 for i, x in enumerate(prefix)]
    changes = [x - y for y, x in zip(prefix, prefix[1:])]
    end, extended = prefix[-1], net(prod(returns), fee)
    six = gain_path(enter(PRINCIPAL, fee) * prod(years), monthly, fee)
    error = D("0.00005")
    stats = dict(first=money(prefix[1]), year1_mean=money(changes[0] / 12),
                 next108_mean=money((end - prefix[1]) / 108), years_1_5=money(prefix[5]),
                 years_6_10=money(net(prod(years[5:]), fee)), losses=losses,
                 fresh_hits=sum(net(x, fee) >= 88000 for x in years),
                 best=money(net(years[top], fee)), best_year=2016 + top,
                 worst=money(net(years[bottom], fee)), worst_year=2016 + bottom,
                 worst_continuing_loss=money(min(changes)), loss_year=2016 + changes.index(min(changes)),
                 worst_year_end_drop_pct=round(float(min(drops)), 5),
                 without_best=money(net(prod(years) / years[top], fee)),
                 at120=money(end), mean120=money((end - PRINCIPAL) / 120),
                 short120=money(520000 - end), closing_range=[money(net(prod(r + sign * error for r in years), fee)) for sign in (-1, 1)],
                 at126=money(extended), short126=money(544000 - extended), mean126=money((extended - PRINCIPAL) / 126),
                 h1_only=money(net(half, fee)), h1_added=money(extended - end),
                 h1_mean=money((extended - end) / 6), next114_mean=money((extended - prefix[1]) / 114),
                 h1_months=dict(crossed=sum(x >= PAY for x in six), losses=sum(x < 0 for x in six),
                                worst=money(min(six)), month=six.index(min(six)) + 1,
                                gap_vs_half=money(sum(six) + end - extended)),
                 spending=spending(years, fee))
    market = data["market"]
    if market is not None:
        five = prod(factors(market, 5))
        six_m = multiplier(data["market_half"])
        stats["market"] = dict(years_6_10=money(net(five, fee)), half_only=money(net(six_m, fee)),
                               from_2021_through_june=money(net(five * six_m, fee)))
    if data["market_10"] is not None:
        estimate = multiplier(data["market_10"])
        stats["market10_estimate"] = [money(net((estimate + s * error) ** 10, fee)) for s in (-1, 0, 1)]
    return stats


def run(data):
    if set(data) != set(NAMES):
        raise ValueError("Require the fixed three funds")
    series, audit, result = {}, {}, {}
    for name in NAMES:
        row = data[name]
        annual, monthly = factors(row["annual"], 10), factors(row["months"], 6)
        h1 = prod(monthly) if row["half"] is None else multiplier(row["half"])
        series[name] = annual + [h1]
        audit[name] = dict(annualized_discrepancy_bp=reconciliation(row),
                           half_source="six B.5 months" if row["half"] is None else "direct total",
                           half_discrepancy_bp=round(float(prod(monthly) - h1) * 10000, 6) if row["half"] is not None else None)
    for label, fee in FEES.items():
        result[label] = {name: score(data[name], series[name], fee) for name in NAMES}
        result[label]["lag"] = {str(lag): {str(length): switch(series, lag, fee, length)
                                           for length in (10, 11)} for lag in (1, 2)}
        result[label]["small"] = dict(flat=money(sell(enter(D(8), fee), fee)),
                                      break_even_pct=round(float(((8 + fee[0]) / (1 - fee[1]) / enter(D(8), fee) - 1) * 100), 6))
    return dict(checks=audit, outcomes=result)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=lambda x: str(x.normalize())).encode()


if __name__ == "__main__":
    raw = json.load(sys.stdin, parse_int=D, parse_float=D)
    report = run(raw)
    report["hashes"] = dict(plan=digest((HOME / "Plan.md").read_bytes()), protocol=digest((HOME / "Protocol.json").read_bytes()),
                            model=digest(Path(__file__).read_bytes()), data=digest(encode(raw)))
    print(json.dumps(report, indent=2, allow_nan=False))
