"""Source and arithmetic checks for the frozen PIP-282 experiment."""
import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from account import Account, COST, EPS, check, close, crossing, price

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ARCHIVE = LAB / "multi_asset"
PREVIOUS = HERE.parent / "creative_contributions"
PIN = HERE / "Seal.json"
OLD = HERE / "original"


def read(path):
    check(path.is_file() and path.resolve() == path, f"input path {path.name}")
    return path.read_bytes()


def digest(path):
    return hashlib.sha256(read(path)).hexdigest()


def load(path):
    return json.loads(read(path))


def table(path):
    with path.open(encoding="ascii", newline="") as s:
        yield from csv.DictReader(s)


def validate():
    files = {
        ARCHIVE / "Lock.json": "c3810abb8d0ad46a6abb8193e8edc2527f8957100e0d327be19ff9678b564475",
        ARCHIVE / "Checked.json": "2a4cb818e78083c9eb3a9cc8b059ecc83c9dfd55b1dbff9eaf7d6f58bbac4a87",
        ARCHIVE / "Adjusted.csv": "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
        PREVIOUS / "Summary.json": "529f731f177cfc0470cbacec4aedc4fe164a927a62e0ad018c824e149d660e9e",
        PREVIOUS / "independent/Agreement.json": "d99d6e5b5a9544c8e12535df5716bab1c02e8a998d22de45aa5f984101e9915d",
        PREVIOUS / "strongest/Result.json": "3b518d87dbec23ca571f0b79d8ca42083a37191128c5bfae28a47dc182e4bec1",
        HERE / "Plan.md": "bfd016291bfc86ad43c04c78cd661eeaefeb86fce028d1b2d73554cf17d24125",
        OLD / "Summary.json": "aea9bf937ba9e3d531c61bc388103579e312a8851caf713bed0a25906a1ff6ed",
        HERE / "independent/DateProof.csv": "eb3e916d6c40bb9313396875be22aa0111f6b7b2dd44d108bfcad324e1789875",
    }
    check(load(HERE / "Design.json")["sha256"] == files[HERE / "Plan.md"], "design lock")
    check(load(ARCHIVE / "Checked.json")["unequal"] == {}, "archived agreement")
    check(load(ARCHIVE / "Lock.json")["files"]["multi_asset/Adjusted.csv"] == files[ARCHIVE/"Adjusted.csv"], "prices")
    check(load(PREVIOUS / "independent/Agreement.json")["mismatches"] == 0, "original agreement")
    for f in ("Accounts.csv", "Months.csv"):
        files[PREVIOUS/f] = load(PREVIOUS / "Summary.json")["files"][f]
    files[PREVIOUS/"strongest/Monthly.csv"] = load(PREVIOUS/"strongest/Result.json")["monthly_sha256"]
    files[OLD / "Seal.json"] = load(OLD / "Summary.json")["seal_sha256"]
    for name, expected in load(OLD / "Summary.json")["files"].items():
        files[OLD / name] = expected
    for f in ("Design.json", "Plan.md", "account.py", "checks.py", "study.py"):
        files[OLD / f] = load(OLD / "Seal.json")["inputs"]["teams/partial_sales/" + f]
    for f in ("Design.json", "Revision.md", "account.py", "checks.py", "study.py"):
        files[HERE / f] = digest(HERE / f)
    for path, expected in files.items():
        check(digest(path) == expected, f"changed {path.name}")
    return {p.relative_to(LAB).as_posix(): v for p, v in files.items()}


def archive():
    timeline = defaultdict(list)
    dates = []
    for row in table(ARCHIVE / "Adjusted.csv"):
        d = row["Date"]
        check(date.fromisoformat(d).isoformat() == d and (not dates or d > dates[-1]), "calendar")
        dates.append(d)
        if "2017-01" <= d < "2026-07":
            values = {k: price(float(row[k])) for k in ("QQQ", "SPY", "IEF")}
            timeline[d[:7]].append((d, values))
    check(len(dates) == 2902 and dates[0] == "2014-12-31" and dates[-1] == "2026-07-17", "archived rows")
    months = [f"{2017 + i // 12}-{i % 12 + 1:02d}" for i in range(114)]
    check(list(timeline) == months and all(len(v) > 15 for v in timeline.values()), "missing month")
    check(timeline[months[0]][0][0] == "2017-01-03" and timeline[months[-1]][-1][0] == "2026-06-30", "boundary")
    check(sum(map(len, timeline.values())) == 2385, "missing day")
    return dict(timeline), dict(
        start="2017-01-03", end="2026-06-30", months=len(months), unique_sessions=2385,
        fund_session_values=2385*3, archive_rows=len(dates), missing_prices=0,
        excluded_partial_month="2026-07", partial_rows_excluded=sum(d >= "2026-07" for d in dates),
        imputed_values=0, price_basis="Adjusted daily closes, no second dividend")
    

def artificial():
    def make(value):
        a = Account("standard")
        a.cash = 0.
        a.units = (value + 1) / (1 - .0005)
        return a
    tight = make(40001.009)
    check(tight.earmark(1, 40000, 4000, True) == 0 and not tight.sales, "too small for a cent")
    limited = make(40200.999)
    amount = limited.earmark(1, 40000, 4000, True)
    check(amount == 199.99 and limited.sales == 1, "partial fee cap")
    close(limited.net(1) - amount, 40000.009, "post-sale principal")
    skipped = make(39999.)
    check(skipped.earmark(1, 40000, 4000, True) == 0 and not skipped.sales, "no surplus")
    sunk = make(80000.)
    prior = sunk.units
    amount = sunk.earmark(1, 40000, 2000, True)
    bought, ratio = crossing(prior, sunk.units, amount, "standard")
    check(.9 < ratio < 1 and sunk.units * .9 < bought < sunk.units, "gap reversal")
    sunk.cash -= amount
    check(sunk.net(.4) < 40000, "later market loss despite guard")
    due = Account("standard")
    due.buy(1., 1)
    due.liquidate(1., 5)
    try:
        due.buy(1., 4)
    except ValueError as e:
        check("unsettled" in str(e), "invalid delay error")
    else:
        raise AssertionError("premature repurchase")
    due.buy(1., 5)
    check(due.buys == 2, "settled cash remained unavailable")
    failures = 0
    for bad in (None, 0, -1, float("nan"), float("inf")):
        try:
            price(bad)
        except ValueError:
            failures += 1
    check(failures == 5, "price rejection")
    return dict(subcent_surplus_payout=0, tight_cap_payout=limited.cash,
                skipped_payout=0, drop_reverses_advantage=True, insufficient_principal_after_later_fall=True,
                premature_repurchase_rejected=True, invalid_adjusted_values_rejected=failures)


def key(row):
    return tuple(row[k] for k in ("start", "fund", "contribution", "cost", "scenario", "policy"))


def match_earlier(accounts, ledgers):
    prior = {}
    for row in table(PREVIOUS / "Accounts.csv"):
        if row["start"] in ("2017-01", "2021-01") and row["strategy"] in ("qqq", "spy", "cash"):
            k = (row["start"], row["strategy"].upper(), int(row["contribution"]), row["cost"], row["mode"])
            check(k not in prior, "duplicate previous")
            prior[k] = row
    prior_month = defaultdict(list)
    for row in table(PREVIOUS / "Months.csv"):
        if row["start"] in ("2017-01", "2021-01") and row["strategy"] in ("qqq", "spy", "cash"):
            k = (row["start"], row["strategy"].upper(), int(row["contribution"]), row["cost"], row["mode"])
            prior_month[k].append(row)
    strongest = load(PREVIOUS / "strongest/Result.json")
    strongest_key = ("2017-01", "QQQ", 2000, "standard", "cash_rolling")
    prior[strongest_key] = strongest["cases"]["cash_rolling"]
    prior_month[strongest_key] = [r for r in table(PREVIOUS / "strongest/Monthly.csv") if r["sensitivity"] == "cash_rolling"]
    matched, records, metrics = [], 0, 0
    biggest = 0.
    month_fields = ("opening", "supplied", "closing", "gain", "earned", "deposit", "external_spent",
                    "fees", "turnover", "buys", "sales", "full_sales", "allocated", "released",
                    "drawdown", "peak_principal_gap")
    account_fields = ("final_cash", "gain", "first_12_gain", "first_16_gain", "after_12_gain",
                      "best_rolling_gain", "worst_rolling_gain", "worst_gain", "losing_months",
                      "fees", "turnover", "buys", "sales", "full_sales", "drawdown", "max_below_principal",
                      "deposits", "total_earned", "supplied", "allocated", "released", "pending")
    paid_fields = ("full_available", "available_shortfall", "available_excess", "spending_phase_gain",
                   "external_spent", "full_from_current", "opening_wealth_used")
    for k, account in accounts.items():
        start, fund, amount, cost, scenario, policy = k
        if fund == "IEF" or cost == "zero":
            continue
        if k == ("2017-01", "QQQ", 2000, "standard", "omit_full", "full"):
            name = "cash_rolling"
            check((account["idle_from"], account["idle_to"]) == ("2025-06", "2026-05"), "best block mismatch")
        elif policy == "full" and scenario in ("base", "interruption"):
            name = "hybrid" if scenario == "base" else "interruption"
        elif policy == "retain" and amount == 0 and scenario == "base":
            name = "retain"
        else:
            continue
        pk = start, fund, amount, cost, name
        earlier = prior[pk]
        local = 0.
        for field in account_fields + (paid_fields if name != "retain" else ()):
            diff = abs(account[field] - float(earlier[field]))
            local = max(diff, local)
            check(diff < EPS, (k, field, diff))
            metrics += 1
        for r, p in zip(ledgers[k], prior_month[pk], strict=True):
            check(r["month"] == p["month"] and (r["release_day"] or "") == p["release_day"], "release date")
            records += 1
            metrics += 2
            for field in month_fields + (("gap_available",) if name != "retain" else ()):
                diff = abs(r[field] - float(p[field]))
                local = max(diff, local)
                check(diff < EPS, (k, r["month"], field, diff))
                metrics += 1
        biggest = max(biggest, local)
        matched.append(dict(start=start, fund=fund, contribution=amount, cost=cost, scenario=scenario,
                            policy=policy, original=name, months=len(ledgers[k]), max_difference=local))
    check(len(matched) == 61, ("archive count", len(matched)))
    return matched, dict(accounts=len(matched), months=records, fields=metrics, tolerance=EPS, max_difference=biggest)


def compare_paths(accounts, ledgers):
    checks = defaultdict(int)
    peaks = defaultdict(float)

    def same(what, first, second, fields):
        for field in fields:
            diff = abs(first[field] - second[field])
            check(diff < EPS, (what, field, diff))
            peaks[what] = max(peaks[what], diff)
            checks[what] += 1
    score_fields = ("gain", "opening", "closing", "allocated", "fees", "gross_gain", "supplied")
    for k, a in accounts.items():
        start, fund, amount, cost, scenario, policy = k
        if policy == "full":
            twin = start, fund, amount, cost, scenario, "partial"
            for x, y in zip(ledgers[k][:60], ledgers[twin][:60], strict=True):
                same("saving_phase", x, y, score_fields)
            if scenario == "flat_gap" and cost == "zero":
                for x, y in zip(ledgers[k], ledgers[twin], strict=True):
                    same("no_cost_no_gap", x, y, score_fields + ("released", "gap_available"))
        if scenario == "flat_gap" and policy == "full":
            ref = start, fund, amount, cost, "base", policy
            for x, y in zip(ledgers[k], ledgers[ref], strict=True):
                same("seller_skips_gap", x, y, score_fields + ("released", "gap_available"))
        if scenario == "delay":
            ref = start, fund, amount, cost, "base", policy
            for x, y in zip(ledgers[k], ledgers[ref], strict=True):
                same("transfer_timing_only", x, y, score_fields)
        if scenario == "gap_down" and policy == "full":
            ref = start, fund, amount, cost, "base", policy
            for x, y in zip(ledgers[k], ledgers[ref], strict=True):
                same("seller_skips_shock", x, y, score_fields + ("released", "gap_available"))
        for r in ledgers[k]:
            check(not r["allocated"] or r["closing"] + EPS >= r["supplied"], "principal cap")
            check(r["pending"] + EPS >= r["allocated"], "release ordering")
            check(not r["buy_date"] or r["buy_date"] <= r["end_day"], "purchase calendar")
            check(not r["release_day"] or r["release_day"][:7] == r["month"], "timing")
            close(r["fees"], COST[cost][0]*(r["buys"]+r["sales"]) + r["turnover"]*COST[cost][1], "ticket charges")
            close(r["closing"], r["cash_close"] + r["invested_close"] - r["exit_reserve"], "closing assets")
            checks["monthly_invariants"] += 6
    return dict(metrics=dict(checks), largest_abs_difference=dict(peaks))


def revision():
    expected = {(*key(r), r["month"]): (r["later"], r["earliest"]) for r in table(HERE / "independent/DateProof.csv")
                if r["originally_later"] == "lead"}
    check(len(expected) == 9, "frozen date cases")
    moved = []
    counts = defaultdict(int)
    rows = fields = 0
    biggest = 0.
    allowed = {"min_daily_value", "monthly_principal_gap", "peak_principal_gap",
               "drawdown", "full_drawdown", "partial_drawdown", "drawdown_reduction",
               "max_below_principal", "spend_max_below_principal"}
    for file in load(OLD / "Summary.json")["files"]:
        for old, new in zip(table(OLD / file), table(HERE / file), strict=True):
            check(old.keys() == new.keys(), "revision columns")
            rows += 1
            fields += len(old)
            for name, value in old.items():
                after = new[name]
                if after == value:
                    continue
                counts[name] += 1
                if name == "min_daily_day":
                    marker = (*key(old), old["month"])
                    check(expected.pop(marker) == (value, after), "unexpected date repair")
                    moved.append(dict(fund=old["fund"], contribution=int(old["contribution"]),
                                      scenario=old["scenario"], month=old["month"], old=value, new=after))
                else:
                    check(name in allowed, ("changed economic field", file, name, value, after))
                    diff = abs(float(after) - float(value))
                    check(diff < 1e-9, ("material correction", file, name, diff))
                    biggest = max(biggest, diff)
    check(not expected, ("uncorrected minimum dates", expected))
    return dict(rows=rows, fields=fields, changed_fields=dict(counts), corrected_dates=moved,
                largest_diagnostic_difference=biggest, changed_cashflows_or_trades=0,
                original_sha256=digest(OLD / "Summary.json"))
