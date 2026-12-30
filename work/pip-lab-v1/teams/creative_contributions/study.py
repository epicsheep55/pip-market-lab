"""PIP-271. Replay archived target vectors on funded balances. Offline only."""
from collections import defaultdict
from datetime import datetime, timezone
import csv
import hashlib
import importlib.util
import io
import json
from math import floor, fsum, isfinite
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STOCK, PANEL = ROOT / "multi_asset", ROOT / "adaptive_panel"
CAPITAL, NEED, SAVE = 40_000, 4_000, 60
AMOUNTS = (0, 250, 500, 1_000, 2_000)
METHODS = ("blend", "spy", "qqq", "cash", "skip_ai_growth", "leader", "exclude")
RUNS = ("retain", "hybrid", "interruption")
PIN = HERE / "Seal.json"
ORIGINAL = HERE / "original"
EPS = 1e-5


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def loaded(path):
    return json.loads(path.read_bytes())


def table(path):
    with path.open(newline="", encoding="ascii") as stream:
        yield from csv.DictReader(stream)


def pack(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def tab(data):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, data[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
    return stream.getvalue().encode("ascii")


def save(name, data):
    path = HERE / name
    require(path.resolve() == path and path.parent == HERE, "output path")
    if not path.exists():
        with path.open("xb") as out:
            out.write(data)
    require(path.read_bytes() == data, "output differs from saved version " + name)
    return sha(path)


def inputs():
    sources = {
        HERE / "Plan.md": "ac899794a8c1d0d030ec11fcbfd9851b981be2185818bb06bec953118129cf92",
        ORIGINAL / "Summary.json": "9811dbb2dd011b00c15c9f2865d714820bac47cc6083b44709e335c359b52b3a",
        ORIGINAL / "Seal.json": "1e9f67f318c87d3fbd9a3634307236e27cb3b4751764d8118730576a67abf0a4",
        STOCK / "Lock.json": "c3810abb8d0ad46a6abb8193e8edc2527f8957100e0d327be19ff9678b564475",
        STOCK / "Checked.json": "2a4cb818e78083c9eb3a9cc8b059ecc83c9dfd55b1dbff9eaf7d6f58bbac4a87",
        STOCK / "results/Evidence.json": "aa5902b04f481692fed36fed29f1634655ba014902cc0dcde081d7e490d3723e",
        PANEL / "Result.json": "70fab74d4118720a2069288be9c42ea3b1a6db3fba3311e2d5296628be892681",
        PANEL / "Agreement.json": "2eed59153250a03c0c8790c9c51c99e159ab9551be537c8c626b70630e2fdc36",
    }
    for file, digest in loaded(ORIGINAL / "Summary.json")["files"].items():
        sources[ORIGINAL / file] = digest
    for file in ("Plan.md", "study.py"):
        sources[ORIGINAL / file] = loaded(ORIGINAL / "Seal.json")["inputs"]["teams/creative_contributions/" + file]
    require(loaded(PANEL / "Agreement.json")["mismatches"] == 0, "PIP-256 check")
    require(loaded(STOCK / "Checked.json")["unequal"] == {}, "PIP-241 check")
    for file in ("multi_asset/engine.py", "multi_asset/Adjusted.csv"):
        sources[ROOT / file] = loaded(STOCK / "Lock.json")["files"][file]
    for folder, proof, files in (
        (STOCK / "results", "Evidence.json", ("Targets.csv", "Accounts.csv")),
        (PANEL, "Result.json", ("Weights.csv", "Accounts.csv", "Late.csv")),
    ):
        for file in files:
            sources[folder / file] = loaded(folder / proof)["digests"][file]
    for path, expected in sources.items():
        require(sha(path) == expected, "changed input " + str(path.relative_to(ROOT)))
    sources[HERE / "study.py"] = sha(HERE / "study.py")
    sources[HERE / "Revision.md"] = sha(HERE / "Revision.md")
    return {f.relative_to(ROOT).as_posix(): v for f, v in sources.items()}


def market():
    spec = importlib.util.spec_from_file_location("historical_241", STOCK / "engine.py")
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    labels, spans, symbols = engine.price_history()
    sessions = dict(zip(labels[13:], spans[13:], strict=True))
    require(len(sessions) == 126 and labels[13] == "2016-01" and labels[-1] == "2026-06", "calendar")
    weights = defaultdict(dict)
    for path in (STOCK / "results/Targets.csv", PANEL / "Weights.csv"):
        for row in table(path):
            key = (row["strategy"], row["month"])
            if key[0] not in METHODS:
                continue
            symbol, w = row["symbol"], float(row["weight"])
            require(symbol in [*symbols, "CASH"] and symbol not in weights[key], "ticker")
            require(0 <= w <= 1 + 1e-12 and key[1] in sessions, "weight")
            weights[key][symbol] = w
    for name in METHODS:
        for month in sessions:
            if month < "2017-01" and name in ("leader", "exclude"):
                continue
            key = name, month
            require(name == "cash" or key in weights, "missing target " + str(key))
            vector = weights[key]
            require(fsum(vector.values()) <= 1 + 1e-12, "excess weights")
            if name in ("leader", "exclude"):
                require(abs(fsum(vector.values()) - 1) < 1e-12, "missing cash")
                vector.pop("CASH")
    base = {}
    for path in (STOCK / "results/Accounts.csv", PANEL / "Accounts.csv", PANEL / "Late.csv"):
        for row in table(path):
            if row["mode"] == "retain" and row["cost"] in ("standard", "stress") and row["strategy"] in METHODS:
                base[row["strategy"], row["start"], row["cost"]] = float(row["cash"])
    return engine, sessions, weights, base


def available(equity, supplied, gap):
    return min(gap, max(0, floor((equity - supplied) * 100 + 1e-7)) / 100)


def events(seq, rule):
    return next((r for r in seq if rule(r)), None)


def history(engine, sessions, weights, strategy, start, cost, contribution, mode):
    key = dict(start=start, strategy=strategy, cost=cost, contribution=contribution, mode=mode)
    bal = engine.Balance(cost, "retain")
    prior, principal = CAPITAL, CAPITAL
    relative = peak = 1.0
    dd = principal_gap = pending = 0.0
    log, gains = [], []
    dates = [m for m in sessions if m >= start]
    for n, month in enumerate(dates, 1):
        spend = mode != "retain" and n > SAVE
        earned = 0 if mode == "interruption" and SAVE < n <= SAVE + 6 else contribution
        deposit, income = (0, earned) if spend else (earned, 0)
        release = pending
        entered_in_cash = not bal.positions
        bal.tally()
        w, clock = weights[strategy, month], sessions[month]
        require(len(clock) > 15 and clock[0][0][:7] == month, "sessions")
        for day, (_, prices) in enumerate(clock):
            if day == 0:
                sales = bal.sell(prices, w)
                buy_day = 3 if sales or bal.delay else 0
                bal.delay = False
            if day == buy_day:
                bal.buy(prices, w)
            value = bal.net_if_closed(prices)
            require(value > 0 and isfinite(value), "valuation")
            # Returns on capital actually available after the last month's flows.
            unit = relative * (value / prior)
            peak = max(peak, unit)
            dd = max(dd, 1 - unit / peak)
            principal_gap = max(principal_gap, principal - value)
        if spend or n == len(dates):
            bal.delay = bool(bal.sell(prices, {}))
            require(not bal.positions and abs(value - bal.cash) < EPS, "closure")
            value = bal.cash
        relative *= value / prior
        allocated = available(value, principal, NEED - income) if spend else 0
        bal.cash += deposit - allocated
        principal += deposit
        closing = bal.net_if_closed(prices)
        gain = value - prior
        require(abs(closing + allocated - prior - deposit - gain) < EPS and bal.cash >= -EPS, "cash change")
        if entered_in_cash and not bal.buys:
            require(gain == 0, "untraded cash had nonzero gain")
        require(allocated == 0 or closing + EPS >= principal, "principal distribution")
        require(income + deposit == earned and not income * deposit, "duplicated take-home")
        gains.append(gain)
        rolling = fsum(gains[-12:]) if n >= 12 else None
        booked, received = income + allocated, income + release
        log.append(dict(**key, n=n, month=month, opening=prior, earned=earned, deposit=deposit,
                        supplied=principal, closing=closing, gain=gain, rolling_12=rolling,
                        spending=int(spend), external_spent=income, allocated=allocated,
                        released=release, release_day=clock[3][0] if release else None,
                        mix_allocated=booked, mix_available=received,
                        gap_allocated=max(NEED - booked, 0) if spend else 0,
                        gap_available=max(NEED - received, 0) if spend else 0,
                        fees=bal.fees, turnover=bal.turnover, buys=bal.buys, sales=bal.sales,
                        full_sales=bal.closures, drawdown=dd, peak_principal_gap=principal_gap))
        prior, pending = closing, allocated
    require(not bal.positions and abs(prior - bal.cash) < EPS, "terminal holdings")
    return summarize(key, log), log


def summarize(key, log):
    spend = [m for m in log if m["spending"]]
    last = log[-1]

    def total(field, rows=log):
        return fsum(m[field] for m in rows)

    def first(field, threshold):
        found = events(log, lambda m: m[field] is not None and m[field] >= threshold)
        return found["month"] if found else None

    gain = total("gain")
    allocated = total("allocated")
    require(abs(last["closing"] + allocated - last["supplied"] - gain) < EPS, "profit identity")
    require(abs(total("released") + last["allocated"] - allocated) < EPS, "release identity")
    require(abs(total("earned") - total("deposit") - total("external_spent")) < EPS, "external identity")
    require(abs(total("mix_allocated") + total("gap_allocated") - len(spend) * NEED) < EPS, "budget")
    allocation_surplus = fsum(max(0, r["mix_available"] - NEED) for r in spend)
    require(abs(total("mix_available") + total("gap_available") - allocation_surplus - len(spend)*NEED) < EPS, "available")
    if key["strategy"] == "cash":
        require(gain == 0 and allocated == 0 and total("fees") == 0 and last["drawdown"] == 0, "cash control")
    hit = events(log, lambda m: (m["rolling_12"] or 0) >= 48_000)
    best = max(log[11:], key=lambda m: m["rolling_12"])
    worst = min(log, key=lambda m: m["gain"])
    average_hit = next((r["month"] for i, r in enumerate(log, 1)
                        if fsum(t["gain"] for t in log[:i]) >= i * NEED), None)
    first_under = events(spend, lambda r: r["gap_allocated"] > 0)
    return dict(**key, months=len(log), end=last["month"], total_earned=total("earned"),
                deposits=total("deposit"), supplied=last["supplied"], final_cash=last["closing"],
                gain=gain, average_gain=gain / len(log), first_12_gain=total("gain", log[:12]),
                first_16_gain=total("gain", log[:16]), after_12_gain=total("gain", log[12:]),
                last_12_gain=total("gain", log[-12:]), last_month_gain=last["gain"],
                first_4k=first("gain", NEED), first_48k=hit["month"] if hit else None,
                first_48k_n=hit["n"] if hit else None, first_48k_supplied=hit["supplied"] if hit else None,
                first_48k_balance=hit["closing"] if hit else None,
                first_48k_gain=hit["rolling_12"] if hit else None,
                first_4k_mean=average_hit, rolling_count=len(log)-11,
                hits_48k=sum(m["rolling_12"] >= 48_000 for m in log[11:]),
                best_rolling_end=best["month"], best_rolling_gain=best["rolling_12"],
                worst_rolling_gain=min(m["rolling_12"] for m in log[11:]),
                months_4k=sum(m["gain"] >= NEED for m in log),
                losing_months=sum(m["gain"] < 0 for m in log), worst_month=worst["month"],
                worst_gain=worst["gain"], drawdown=last["drawdown"],
                max_below_principal=last["peak_principal_gap"],
                fees=total("fees"), turnover=total("turnover"), buys=int(total("buys")),
                sales=int(total("sales")), full_sales=int(total("full_sales")),
                spending_months=len(spend), start_spending_cash=spend[0]["opening"] if spend else None,
                spending_phase_gain=total("gain", spend), external_spent=total("external_spent"),
                allocated=allocated, released=total("released"), pending=last["allocated"],
                full_allocations=sum(m["mix_allocated"] >= NEED for m in spend),
                partial_allocations=sum(0 < m["allocated"] < NEED - m["external_spent"] for m in spend),
                zero_allocations=sum(m["allocated"] == 0 for m in spend),
                first_short=first_under["month"] if first_under else None,
                full_available=sum(m["mix_available"] >= NEED for m in spend),
                full_from_current=sum(m["gain"] + m["external_spent"] >= NEED for m in spend),
                target=len(spend) * NEED, allocated_shortfall=total("gap_allocated"),
                available_shortfall=total("gap_available"), available_excess=allocation_surplus,
                opening_wealth_used=max(0, min(allocated, allocated - total("gain", spend))),
                ending_below_supplied=max(0, last["supplied"] - last["closing"]))


def trial(opening, principal, gap, rate, shocked):
    wealth, total_paid, full, profits = opening, 0, 0, 0
    for i in range(120):
        delta = wealth * (-0.30 if shocked and not i else rate)
        wealth += delta
        paid = available(wealth, principal, gap)
        wealth -= paid
        if not i:
            first, first_balance = paid, wealth
        full += int(paid == gap)
        total_paid += paid
        profits += delta
    require(abs(wealth + total_paid - opening - profits) < EPS, "trial identity")
    return dict(first_allocation=first, first_close=first_balance, full=full, allocated=total_paid,
                shortfall=120 * gap - total_paid, final_cash=wealth, gain=profits,
                below_switch=max(0, opening - wealth))


def smooth(annual_pct, contribution):
    rate = (1 + annual_pct / 100) ** (1 / 12) - 1
    gap, principal, wealth = NEED - contribution, CAPITAL, CAPITAL
    gains = []
    row = dict(annual_pct=annual_pct, contribution=contribution, monthly_rate=rate,
               required_4k=NEED / rate if rate else None, required_gap=gap / rate if rate else None)
    columns = ("first_48k", "whole_month", "hybrid_month")
    tags = ("rolling", "whole", "hybrid")
    for field, tag in zip(columns, tags):
        row.update({field: None, tag + "_capital": None, tag + "_supplied": None, tag + "_gain": None})
    for n in range(1, 721):
        delta = wealth * rate
        wealth += delta + contribution
        principal += contribution
        gains.append(delta)
        require(abs(wealth - principal - fsum(gains)) < 1e-4, "conditional identity")
        tests = (n >= 12 and fsum(gains[-12:]) >= 48_000, wealth * rate >= NEED, wealth * rate >= gap)
        for field, tag, hit in zip(columns, tags, tests):
            if hit and row[field] is None:
                row[field] = n
                row[tag + "_capital"] = wealth
                row[tag + "_supplied"] = principal
                row[tag + "_gain"] = wealth - principal
        if all(row[k] is not None for k in columns):
            break
    for prefix, shock in (("smooth_", False), ("shock_", True)):
        exists = row["hybrid_month"] is not None
        outcome = trial(row["hybrid_capital"] or CAPITAL, row["hybrid_supplied"] or CAPITAL, gap, rate, shock)
        row.update({prefix + k: v if exists else None for k, v in outcome.items()})
    return row


def check():
    require(available(51_000, 50_000, 4_000) == 1_000, "prior gains only")
    require(available(39_999, 40_000, 3_000) == 0, "no negative payment")
    require(available(333_333.335, 333_333, 3_000) == .33, "cent floor")
    require(available(100_000, 40_000, 3_000) == 3_000, "earnings offset")
    require(50_000 + 2_000 - 50_000 - 2_000 == 0, "round trip")
    require(smooth(0, 2_000)["first_48k"] is None, "deposits mistaken for gains")


def revision():
    changes, changed_fields = [], defaultdict(int)
    max_drift, compared = 0., 0
    for name in ("Accounts.csv", "Months.csv", "Smooth.csv"):
        for previous, current in zip(table(ORIGINAL / name), table(HERE / name), strict=True):
            require(previous.keys() == current.keys(), "schema changed")
            compared += 1
            for field, x in previous.items():
                y = current[field]
                if x == y:
                    continue
                changed_fields[field] += 1
                if field == "losing_months":
                    changes.append(dict(**{k: current[k] for k in ("start","strategy","contribution","cost","mode")},
                                        original=int(x), revised=int(y)))
                else:
                    require(field in {"gain","average_gain","first_12_gain","first_16_gain","after_12_gain",
                                      "last_12_gain","last_month_gain","first_48k_gain","best_rolling_gain",
                                      "worst_rolling_gain","worst_gain","spending_phase_gain",
                                      "opening_wealth_used","rolling_12"}, "unexpected field change " + field)
                    difference = abs(float(x) - float(y))
                    require(difference < EPS, "material difference " + field)
                    max_drift = max(difference, max_drift)
    return dict(rows_compared=compared, changes=changes, maximum_gain_difference=max_drift,
                original_summary_sha256=sha(ORIGINAL / "Summary.json"), changed_field_counts=changed_fields)


def run():
    require(loaded(PIN)["inputs"] == inputs(), "unsealed")
    check()
    engine, sessions, weights, base = market()
    months, accounts, checked = [], [], []
    for start in ("2016-01", "2017-01", "2021-01"):
        for name in METHODS:
            if start < "2017-01" and name in ("leader", "exclude"):
                continue
            for cost in ("standard", "stress"):
                for amount in AMOUNTS:
                    for mode in RUNS:
                        account, ledger = history(engine, sessions, weights, name, start, cost, amount, mode)
                        baseline = base.get((name, start, cost))
                        if amount == 0 and mode == "retain" and baseline is not None:
                            error = abs(baseline - account["final_cash"])
                            require(error < EPS, "archive mismatch " + str((start, name, cost, error)))
                            checked.append(error)
                        accounts.append(account)
                        months.extend(ledger)
    require(len(checked) == len(base) == 34, "archived endpoint count")
    clocks = [smooth(rate, amount) for rate in (0, 4, 6, 8) for amount in AMOUNTS]
    digests = {name: save(name, tab(rows)) for name, rows in (
        ("Accounts.csv", accounts), ("Months.csv", months), ("Smooth.csv", clocks))}
    def featured(a):
        return (a["start"] in ("2017-01", "2021-01") and a["cost"] == "standard" and
                a["strategy"] in ("blend", "leader", "spy", "qqq", "cash") and
                (a["contribution"] == 1000 or (a["contribution"] == 0 and a["mode"] == "retain")))
    summary = dict(task="PIP-271", revision=2, correction=revision(), status="historical simulations and conditional arithmetic only",
                   scope="USD nominal. Contributions excluded from gain. Payouts earmarked at close and released next month.",
                   seal=sha(PIN), files=digests, archived_controls=len(checked),
                   max_control_difference=max(checked), accounts=len(accounts), account_months=len(months),
                   unique_months=len(sessions), trading_sessions=sum(map(len, sessions.values())),
                   missing_prices=0, partial_months_excluded=["2026-07"], real_trades=0,
                   headline=[a for a in accounts if featured(a)], conditional=clocks,
                   historical_first_year_passes=sum(a["first_12_gain"] >= 48_000 for a in accounts),
                   historical_average_passes=sum(a["average_gain"] >= NEED for a in accounts))
    print("Summary", save("Summary.json", pack(summary)))
    print(len(accounts), "accounts,", len(months), "months,", len(checked), "archived controls")


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    if sys.argv[1:] == ["seal"]:
        require(not PIN.exists(), "already sealed")
        print(save("Seal.json", pack(dict(utc=datetime.now(timezone.utc).isoformat(), inputs=inputs()))))
    else:
        require(not sys.argv[1:], "unknown option")
        run()
