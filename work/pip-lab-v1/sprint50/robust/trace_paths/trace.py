"""Read only the frozen monthly paths and published result metadata. Python 3.12."""
import csv
import io
import json
import sys
from collections import defaultdict
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "pulse33"
PINS = {
    "ideas/Result.json": "a4b2cfc48ad924207c478e8a4d752f185b3ee3d5d8164fa794457ae119f9c5c1",
    "ideas/critic/Check.json": "b205cfd98b6709edf50c44d517828c8541013b929464d47eff94010415a0e403",
    "robustness/Result.json": "db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af",
    "robustness/Months.csv": "6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71",
}
START = D(40000)
GOAL = D(4000)
CALENDAR = {
    ("stock", "full"): (2016, 126), ("stock", "early"): (2016, 60),
    ("stock", "late"): (2021, 66), ("crypto", "Long"): (2020, 83),
    ("crypto", "Late"): (2024, 35),
}


def require(ok, text):
    if not ok:
        raise ValueError(text)


def load(name):
    raw = (SOURCE / name).read_bytes()
    require(sha256(raw).hexdigest() == PINS[name], name)
    return (json.loads(raw, parse_float=D) if name.endswith(".json")
            else csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def dates(market, period):
    year, n = CALENDAR[market, period]
    return [f"{year + i // 12:04}-{i % 12 + 1:02}" for i in range(n)]


def money(value):
    return format(value, ".2f")


def audit():
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    stock, crypto = load("ideas/Result.json"), load("robustness/Result.json")
    require(stock["research_only"] and crypto["research_only"]
            and stock["orders"] == crypto["orders"] == 0, "simulation metadata")
    paths, metrics, halted = {}, [], []

    def check(path_id, rows, source):
        market, period, fee, rule = path_id
        require(path_id not in paths, "duplicate case")
        calendar = dates(market, period)
        require([m for m, _ in rows] == calendar, f"month gap {path_id}")
        balance = [START] + [value for _, value in rows]
        delta = [b - a for a, b in zip(balance, balance[1:])]
        n, end = len(rows), balance[-1]
        average = (end - START) / n
        later = (end - balance[12]) / (n - 12)
        losses = sum(x < 0 for x in delta)
        hits = sum(x >= GOAL for x in delta)
        if market == "stock":
            expected = [source[k] for k in ("cash", "average_monthly_net", "first_12_net",
                        "subsequent_net", "worst_month_net")]
            observed = [end, average, balance[12] - START, end - balance[12], min(delta)]
            require(all(abs(D(a) - b) < D("0.000001") for a, b in zip(expected, observed)),
                    f"stock totals {path_id}")
            require((losses, hits) == (source["losing_months"], source["months_at_least_4000"]),
                    "stock counts")
        else:
            expected = [source[k] for k in ("end_usd", "monthly_net_usd", "first12_net_usd",
                        "later_monthly_net_usd", "worst_month_usd")]
            observed = [end, average, balance[12] - START, later, min(delta)]
            require(all(abs(D(a) - b) <= D("0.005") for a, b in zip(expected, observed)),
                    f"crypto totals {path_id}")
            require((losses, hits) == (source["loss_months"], source["reached_4000_months"]),
                    "crypto counts")
        require(n == source["months"], "duration")
        paths[path_id] = rows
        metrics.append(dict(market=market, period=period, fee=fee, rule=rule, start=calendar[0],
            last=calendar[-1], months=n, month12=money(balance[12]), month16=money(balance[16]),
            final=money(end), avg=money(average), first12_avg=money((balance[12] - START) / 12),
            after12_avg=money(later), first12_pass=balance[12] >= START + 12 * GOAL,
            first16_pass=balance[16] >= START + 16 * GOAL, after12_pass=later >= GOAL,
            overall_pass=average >= GOAL, hit_months=hits, loss_months=losses,
            worst_month=calendar[delta.index(min(delta))], worst_change=money(min(delta))))

    for r in load("ideas/critic/Check.json")["cases"]:
        if r["capital"] != START:
            continue
        period, fee, rule = r["period"], r["cost"], r["rule"]
        mode = fee if period == "full" else fee + "_" + period
        rows = [(m["month"], D(m["closing"])) for m in r["monthly"]]
        require(rows[-1][1] == D(r["cash"]), "stock terminal balance")
        check(("stock", period, fee, rule), rows, stock["accounts"]["40000"][mode][rule])

    raw = defaultdict(list)
    for r in load("robustness/Months.csv"):
        if D(r["budget_usd"]) != START:
            continue
        key = ("crypto", r["span"], r["cost"], r["strategy"])
        prior = raw[key][-1][1] if raw[key] else START
        amount = D(r["liquidation_usd"])
        require(abs(amount - prior - D(r["change_usd"])) <= D("0.000000000002"), "change")
        if r["open_positions"] == "0":
            require(amount == D(r["cash_usd"]), "no inventory")
        raw[key].append((r["month"], amount))
    for r in crypto["cases"]:
        if D(r["budget_usd"]) != START:
            continue
        key = ("crypto", r["span"], r["cost"], r["strategy"])
        if r["status"] == "withheld":
            require(key not in raw and r["end_usd"] is None and r["monthly_net_usd"] is None,
                    "withheld path carries prices")
            halted.append({field: r[field] for field in ("strategy", "span", "cost", "status",
                "months", "completed_months", "blocked_exit", "blocked_asset", "blocked_units",
                "required_share_pct", "open_assets", "end_usd", "monthly_net_usd")})
            continue
        require(r["open_positions"] == 0, "terminal inventory")
        check(key, raw.pop(key), r)
    require(not raw and len(paths) == 34 and len(halted) == 2, "coverage")
    require({r["cost"] for r in halted} == {"Base", "Stress"}, "missing cost")
    prefix = {}
    for rule in ("spy", "equal", "strategy", "cash"):
        early = paths["stock", "early", "standard", rule]
        full = paths["stock", "full", "standard", rule]
        gaps = [abs(a[1] - b[1]) for a, b in zip(early, full)]
        prefix[rule] = dict(equal_exact=sum(x == 0 for x in gaps),
            equal_cents=sum(money(a[1]) == money(b[1]) for a, b in zip(early, full)),
            maximum_difference_usd=str(max(gaps)))
    investments = [r for r in metrics if r["rule"].lower() != "cash"]
    stock_months = set(dates("stock", "full"))
    crypto_months = set(dates("crypto", "Long"))
    result = {
        "source_sha256": PINS, "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "underlying_source_sha256_as_reported": {"stock": stock["source"]["sha256"],
                                                "crypto": crypto["source_sha256"]},
        "completed": len(paths), "invested": len(investments), "cash": len(paths) - len(investments),
        "withheld": halted, "scenario_months": sum(map(len, paths.values())),
        "invested_scenario_months": sum(r["months"] for r in investments),
        "distinct_months": len(stock_months | crypto_months),
        "shared_months": len(stock_months & crypto_months),
        "invested_rule_and_window": len({(r["market"], r["rule"], r["period"]) for r in investments}),
        "invested_rule_and_start": len({(r["market"], r["rule"], r["start"]) for r in investments}),
        "invested_rules": len({(r["market"], r["rule"]) for r in investments}),
        "stock_early_vs_full_first60": prefix,
        "passes": {k: sum(r[k] for r in metrics) for k in (
            "first12_pass", "first16_pass", "after12_pass", "overall_pass")},
        "first16_cases": [r for r in metrics if r["first16_pass"]],
    }
    return result, metrics


if __name__ == "__main__":
    summary, rows = audit()
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = buffer.getvalue().encode("ascii")
    summary["cases_sha256"] = sha256(data).hexdigest()
    payload = json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n"
    for name, contents in (("Cases.csv", data), ("Result.json", payload.encode("ascii"))):
        destination = HERE / name
        if destination.exists():
            require(destination.read_bytes() == contents, f"{name} differs, preserve original")
        else:
            with destination.open("xb") as f:
                f.write(contents)
    print(payload)
