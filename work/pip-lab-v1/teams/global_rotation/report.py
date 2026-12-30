"""Summaries and fail-closed checks. No funding or external I/O."""
from collections import defaultdict
import csv
import json
import statistics
from replay import HERE, SRC, BASE, FIXED, engine, require, sha, json_save, csv_save


def table(name, root=HERE):
    with (root / (name + ".csv")).open("r", encoding="ascii", newline="") as f:
        rows = list(csv.DictReader(f))
    labels = {"strategy", "cost", "mode", "start", "end", "symbol", "peak_day", "trough_day", "month"}
    counts = {"months", "buys", "sales", "closures", "loss_months", "goal_months", "full_payouts"}
    for row in rows:
        for key in row:
            if key not in labels:
                row[key] = int(row[key]) if key in counts else float(row[key])
    return rows


def key(row):
    return row["strategy"], row["cost"], row["mode"]


def grouped(name, n):
    got = defaultdict(list)
    for r in table(name):
        got[key(r)].append(r)
    require(len(got) == 156 and all(len(t) == n for t in got.values()), "wrong size " + name)
    return got


def same(x, y):
    return x == y if isinstance(x, str) else abs(x-y) < 1.e-6


def control_match(rows, name):
    previous = [r for r in table(name, SRC/"results") if r["strategy"] in ("spy", "qqq", "cash")]
    checked = 0
    for r in previous:
        date = "month" if name == "Months" else "start"
        candidates = [z for z in rows[key(r)] if z[date] == r[date]]
        require(len(candidates) == 1 and all(same(r[k], candidates[0][k]) for k in r), "prior control " + name)
        checked += 1
    require(checked > 0, "empty controls")
    return checked


def period(log):
    vals = [x["closing"] for x in log]
    worst = min(log, key=lambda m: m["net"])
    peak, draw = log[0]["opening"], 0.
    paid = 0.
    for m in log:
        paid += m["paid"]
        eq = m["closing"] + paid
        peak = max(peak, eq)
        draw = max(draw, 1-eq/peak)
    return dict(begin=log[0]["month"], through=log[-1]["month"], months=len(log),
                open_net=log[0]["opening"], close_net=vals[-1], net=sum(m["net"] for m in log),
                fees=sum(m["fees"] for m in log), paid=paid, paid_in_full=sum(m["paid"] == 4000 for m in log),
                losing=sum(m["net"] < 0 for m in log), at_goal=sum(m["net"] >= 4000 for m in log),
                worst_month=worst["month"], worst_gain=worst["net"], month_end_drawdown=draw)


def pack(v):
    if isinstance(v, dict):
        return {k: pack(x) for k, x in v.items()}
    if isinstance(v, list):
        return [pack(x) for x in v]
    return round(v, 2) if isinstance(v, float) else v


def summarize():
    for file, expected in json.loads((HERE/"Score.json").read_bytes())["outputs"].items():
        require(sha(HERE/file) == expected, "changed run " + file)
    for file, expected in json.loads((HERE/"Calculation.json").read_bytes())["before_score"].items():
        require(sha(HERE/file) == expected, "changed method " + file)
    coverage = json.loads((HERE/"Coverage.json").read_bytes())
    groups = grouped("Accounts", 1)
    accounts = {k: rows[0] for k, rows in groups.items()}
    monthly = grouped("Months", 126)
    starts = grouped("Starts", 115)
    segments = grouped("Segments", 2)
    prior = {name: control_match(rows, name) for name, rows in [
        ("Accounts", groups), ("Months", monthly), ("Starts", starts)]}
    require(sum(prior.values()) == 18*(1+126+115), "benchmark checks")
    for k, account in accounts.items():
        log = monthly[k]
        require(all(m["month"] < n["month"] and same(m["closing"], n["opening"])
                    for m, n in zip(log, log[1:])), "balance reset")
        require(all(same(m["net"], m["closing"] + m["paid"] - m["opening"]) for m in log),
                "gain counted twice")
        require(all(m["paid"] == 0 or (0 < m["paid"] <= 4000 and m["closing"] >= 40000-1e-6)
                    for m in log), "excessive payout")
        require(same(account["cash"] + account["paid"] - 40000, account["net"]), "end value")
        require(same(account["cash"], log[-1]["closing"]), "last mark")
        require([m["month"] for m in log[:115]] == [r["start"] for r in starts[k]], "start months")
        for run in starts[k] + segments[k]:
            require(same(run["cash"] + run["paid"] - 40000, run["net"]), "fresh net")
        require(same(starts[k][0]["cash"], log[11]["closing"]), "twelve-month mark")
        if k[0] in ("adaptive", "fixed") and k[2] == "retain":
            require(sum(m["closures"] for m in log[:-1]) == 0, "interim closure")
    periods, years, summary = [], [], {}
    for (name, cost, mode), log in monthly.items():
        lab = dict(strategy=name, cost=cost, mode=mode)
        for part, subset in (("first12", log[:12]), ("first16", log[:16]), ("remaining114", log[12:]),
                             ("early60", log[:60]), ("later66", log[60:]), ("all", log)):
            periods.append(dict(**lab, period=part, **period(subset)))
        runs = starts[name, cost, mode]
        fixed = starts["fixed", cost, mode]
        for sample in ("monthly", "january"):
            pairs = [(r, other) for r, other in zip(runs, fixed, strict=True)
                     if sample == "monthly" or r["start"].endswith("-01")]
            pts = [r for r, _ in pairs]
            require(len(pts) == (115 if sample == "monthly" else 10), "annual periods")
            lowest, highest = min(pts, key=lambda r: r["net"]), max(pts, key=lambda r: r["net"])
            years.append(dict(**lab, sample=sample, n=len(pts), minimum_start=lowest["start"],
                              min_gain=lowest["net"], median_gain=statistics.median(p["net"] for p in pts),
                              max_gain=highest["net"], maximum_start=highest["start"],
                              loss_count=sum(p["net"] < 0 for p in pts),
                              gain_48k=sum(p["net"] >= 48000 for p in pts),
                              twelve_payments=sum(p["full_payouts"] == 12 for p in pts),
                              ahead_fixed=sum(p["net"] > o["net"] + 1.e-6 for p, o in pairs),
                              tied_fixed=sum(same(p["net"], o["net"]) for p, o in pairs),
                              smaller_drop=sum(p["drawdown"] < o["drawdown"] - 1e-12 for p, o in pairs)))
    csv_save("Periods.csv", periods)
    csv_save("Annual.csv", years)
    for n in BASE:
        r = accounts[n, "standard", "retain"]
        paid = accounts[n, "standard", "pay"]
        a = next(x for x in years if key(x) == (n, "standard", "retain") and x["sample"] == "monthly")
        summary[n] = dict(final=r["cash"], avg_gain=r["net"]/126, drawdown_pct=r["drawdown"]*100,
                          losing_months=r["loss_months"], gain_4k_months=r["goal_months"],
                          full_closures=r["closures"], stress_final=accounts[n, "stress", "retain"]["cash"],
                          worst_12_gain=a["min_gain"], median_12_gain=a["median_gain"], best_12_gain=a["max_gain"],
                          paid=paid["paid"], pay_final=paid["cash"], full_payments=paid["full_payouts"])
    a = accounts["adaptive", "standard", "retain"]
    f = accounts["fixed", "standard", "retain"]
    first = monthly["adaptive", "standard", "retain"]
    matched = monthly["fixed", "standard", "retain"]
    best = coverage["standalone_order"][0]
    protective = []
    for cost in ("standard", "stress"):
        byrule = {n: [accounts[n, cost, "retain"], *segments[n, cost, "retain"]] for n in ("adaptive", "fixed")}
        for x, y in zip(byrule["adaptive"], byrule["fixed"], strict=True):
            protective.append(dict(cost=cost, start=x["start"], end=x["end"], cash_gap=x["cash"]-y["cash"],
                                   drop_reduction_points=100*(y["drawdown"]-x["drawdown"]),
                                   passes=x["cash"] >= y["cash"] and x["drawdown"] < y["drawdown"]))
    csv_save("Protection.csv", protective)
    with (HERE / "Signals.csv").open("r", newline="") as stream:
        signals = list(csv.DictReader(stream))
    diagnostics = []
    for sig, x, y in zip(signals, first, matched, strict=True):
        require(sig["month"] == x["month"] == y["month"] and sig["through"] < sig["first"], "signal date")
        diagnostics.append(dict(month=x["month"], state=sig["state"], adaptive_return=x["net"]/x["opening"],
                                fixed_return=y["net"]/y["opening"], delta_points=100*(x["net"]/x["opening"]-
                                y["net"]/y["opening"]), adaptive_fees=x["fees"], fixed_fees=y["fees"]))
    csv_save("Timing.csv", diagnostics)
    brief = dict(id="PIP-266", currency="USD", start=coverage["scored_first"], end=coverage["scored_last"],
                 scored_sessions=coverage["scored_sessions"], months=126, july_sessions_excluded=12, missing=0,
                 starting_cash=40000, fee_model="1 USD + 5 bp per side, stress 1 USD + 20 bp",
                 status="Historical simulation only. Protection and income criteria failed. No trading authority.",
                 checks=prior, decisions=coverage["states"], largest_8_dollar_initial_ticket=coverage["first_ticket_on_8"],
                 retained_cash_difference=a["cash"]-f["cash"], daily_drop_reduction_points=100*(f["drawdown"]-a["drawdown"]),
                 protection_passes=sum(p["passes"] for p in protective), protection_tests=len(protective),
                 adaptive_first12=first[11]["closing"], adaptive_first16=first[15]["closing"],
                 annual_starts=115, target_annual_gain=48000,
                 primary_annual_hits=sum(p["net"] >= 48000 for p in starts["adaptive","standard","retain"]),
                 standalone_winner=best, adaptive_without_winner=accounts[f"adaptive_no_{best}","standard","retain"]["cash"],
                 fixed_without_winner=accounts[f"fixed_no_{best}","standard","retain"]["cash"],
                 comparisons=summary)
    json_save("Summary.json", pack(brief))
    print("Checked", sum(prior.values()), "legacy controls,", len(years), "annual summaries")


if __name__ == "__main__":
    summarize()
