"""Offline market section reconciliation. No portal or source code is executed."""
import ast
from collections import Counter
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re

DESKS = Path(__file__).resolve().parents[2]
PORTAL = DESKS / "operator/portal"
CAPITAL = D(40000)


def data(path):
    return json.loads((DESKS / path).read_bytes())


def table(path):
    with (DESKS / path).open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def require(ok, what):
    if not ok:
        raise ValueError(what)


def cents(value):
    return D(value).quantize(D(".01"))


def draft():
    raw = {name: (PORTAL / name).read_bytes() for name in ("build.py", "desk.js", "draft/Pip.html")}
    first = ast.parse(raw["build.py"])
    pins = next(ast.literal_eval(n.value) for n in first.body if isinstance(n, ast.Assign)
                and getattr(n.targets[0], "id", "") == "PINS")
    for key in ("operator/StockReview.json", "stock_trial/Summary.json", "crypto/Result.json",
                "route_roles/Summary.json", "diversify/Summary.json", "diversify/Months.csv",
                "dependence/Summary.json"):
        require(pins["desks33/" + key] == sha256((DESKS / key).read_bytes()).hexdigest(), "builder pin " + key)
    page = raw["draft/Pip.html"].decode("utf-8").replace("\r\n", "\n")
    packet, = re.findall(r'<script type="application/json" id="packet">(.*?)</script>', page, re.S)
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    require(script.strip() == raw["desk.js"].decode("utf-8").replace("\r\n", "\n").strip(), "draft script drift")
    return json.loads(packet), script, {name: sha256(blob).hexdigest() for name, blob in raw.items()}


def liquid_paths(packet):
    source = data("diversify/Summary.json")
    months, trades = table("diversify/Months.csv"), table("diversify/Trades.csv")
    require(source["small"] == {"start_usd": "8.00", "end_usd": "8.00", "minimum_budget_usd": "10.00",
                                "orders": 0}, "$8 assumptions")
    def key(row):
        return "/".join(row[k] for k in ("span", "policy", "cost"))
    answers, series = {}, {}
    require(len(packet["paths"]) == 8, "account count")
    for name, projected in packet["paths"].items():
        summary, = [account for account in source["accounts"] if key(account) == name]
        require(summary == projected["stats"], "chart inputs")
        ledger = [r for r in months if key(r) == name]
        fills = [t for t in trades if key(t) == name]
        span, policy, fee = name.split("/")
        start, periods = {"Long": (2020, 78), "Late": (2024, 30)}[span]
        dates = [f"{start+i//12}-{i%12+1:02d}" for i in range(periods)]
        require([r["month"] for r in ledger] == dates == projected["labels"][1:]
                and summary["months"] == periods, "schedule")
        path = [CAPITAL] + [D(r["liquid"]) for r in ledger]
        require([cents(n) for n in path] == list(map(lambda x: D(str(x)), projected["path"])), "chart point")
        changes = [b - a for a, b in zip(path, path[1:])]
        require(sum(n < 0 for n in changes) == summary["loss_months"], "loss periods")
        drawdown = max(100 * (1 - value / max(path[:i+1])) for i, value in enumerate(path))
        computed = {"start_usd": CAPITAL, "end_usd": path[-1], "net_usd": path[-1]-CAPITAL,
                    "first12_net_usd": path[12]-CAPITAL, "monthly_net_usd": (path[-1]-CAPITAL)/periods,
                    "later_monthly_net_usd": (path[-1]-path[12])/(periods-12),
                    "monthly_drawdown_pct": drawdown, "fees_usd": sum(D(r["charge"]) for r in fills),
                    "withdrawals_usd": 0}
        for k, value in computed.items():
            require(cents(value) == D(summary[k]), (name, k, str(value), summary[k]))
        require(sum(int(r["closed"]) for r in fills) == summary["closures"]
                and sum(r["leg"] in {"Sell", "End"} for r in fills) == summary["sales"], "liquidation count")
        require(summary["status"] == "settled_after_final_exit" and not summary["hit_average"]
                and summary["refused"] == 0 and path[-1] < CAPITAL + 4000*periods, "settled comparison")
        series[name] = path
    for claim in source["comparisons"]:
        span, cost = claim["span"], claim["cost"]
        delta = cents(series[f"{span}/Rotate/{cost}"][-1] - series[f"{span}/Split/{cost}"][-1])
        require(delta == D(claim["rotate_less_split_usd"]), "rotation difference")
        answers[f"{span}/{cost}"] = str(delta)
    return {"points_excluding_starts": sum(len(p)-1 for p in series.values()),
            "rotation_minus_split": answers, "small_orders": source["small"]["orders"]}


def stocks(packet, script):
    source, replay = data("stock_trial/Summary.json"), data("stock_trial/critic/Check.json")
    cases = packet["stockTrial"]
    require(all(cases[k] == v for k, v in source["cases"].items()), "stock projection")
    require(source["coverage"]["untouched_dates"] == 0 and source["coverage"]["unknown_fills"] is True,
            "survivor limits")
    full = {(r["rule"], r["basis"]): r for r in replay["runs"] if r["period"] == "full" and r["mode"] == "retain"}
    comparisons, old_display = {}, {}
    for costs, basis in (("lower", 1), ("standard", 5), ("stress", 20)):
        for policy in ("filter", "equal", "spy", "cash"):
            actual, shown = full[policy, basis], cases[policy][costs]
            require(len(actual["months"]) == 126 and actual["months"][0]["month"] == "2016-01"
                    and actual["months"][-1]["month"] == "2026-06", "stock period")
            for k in ("fees", "cash", "gain"):
                require(cents(actual[k]) == D(shown[k]), "stock " + k)
            require(cents(100*D(actual["drawdown"])) == cents(shown["drawdown_pct"])
                    and actual["closures"] == shown["full_closures"], "stock loss or exit count")
        exact = cents(D(full["filter", basis]["cash"]) - D(full["equal", basis]["cash"]))
        require(str(exact) == source["change_vs_controls"][f"full_{basis}"]["equal"], "filter difference")
        rounded = D(cases["filter"][costs]["cash"]) - D(cases["equal"][costs]["cash"])
        comparisons[costs] = str(exact)
        if rounded != exact:
            old_display[costs] = str(rounded)
    rolling = {(r["rule"], r["period"]): D(r["cash"]) for r in replay["runs"]
               if re.fullmatch(r"[0-9]{4}-[0-9]{2}", r["period"])}
    begins = [date for strategy, date in rolling if strategy == "filter"]
    ahead = sum(rolling["filter", d] > rolling["equal", d] for d in begins)
    require(len(begins) == 115 and ahead == 23 and not any(rolling["filter", d] >= 88000 for d in begins),
            "overlapping years")
    withdrawn, = [r for r in replay["runs"] if r["rule"] == "filter" and r["mode"] == "pay"]
    payments = [D(m["payout"]) for m in withdrawn["months"]]
    require(sum(p > 0 for p in payments) == 46 and max(payments) < 4000 and cents(sum(payments)) == D("41203.96")
            and cents(withdrawn["cash"]) == D("39558.04") and
            cents(sum(payments)+D(withdrawn["cash"])-CAPITAL) == D("40762.00"), "withdrawal terms")
    return {"correct_delta": comparisons, "rounded_endpoint_differences": old_display,
            "uses_rounded_subtraction": "signed(f.cash-u.cash)" in script, "annual_ahead": ahead,
            "annual_starts": len(begins), "partial_payment_months": 46, "full_payments": 0}


def crypto(packet):
    study, archive = data("dependence/Summary.json"), data("dependence/Day.json")
    short, routes = data("crypto/Result.json"), data("route_roles/Summary.json")
    counts = study["public_day"]
    require(packet["history"] == {k: study[k] for k in ("public_day", "dependence")}, "voter evidence")
    require(len(archive["per_window"]) == 14 and sum(r["n"] for r in archive["per_window"]) == counts["rows"] == 5073
            and counts["first_pool"] + counts["repeated_pool"] == counts["rows"], "reviews")
    require(counts["approved"] == 11 and counts["ordered_review"]["approvals_on_first_pool"] == 0 and
            counts["ten_or_more"] == sum(counts["histogram_zero_to_twelve"][10:]) == 12 and
            counts["issuer_warning_at_ten"] == 1 and counts["realized_result"] is None, "approval evidence")
    role_yes = Counter()
    require([w["index"] for w in archive["per_window"] if not w["n"]] == [9, 10, 11, 12, 13], "empty windows")
    for window in archive["per_window"]:
        if window["n"]:
            role_yes.update(window["role_yes"])
    require(dict(role_yes) == study["dependence"]["role_yes"] and len(role_yes) == 12, "role votes")
    same = set(study["dependence"]["identical_decisions"])
    matched = [p for key, p in archive["exact_tables"].items() if set(key.split("|")) <= same]
    require(len(matched) == 3 and all((p["yy"], p["nn"], p["agree"]) == (68, 5005, 5073) for p in matched)
            and len(archive["exact_tables"]) == 32 and len(archive["unresolved_yy_bounds"]) == 34, "vote overlap")
    require(packet["replay"]["roles"] == short["roles"] and packet["route"] == routes["coverage"], "diagnostic")
    for version, calls in (("original", 144), ("proposed", 72)):
        run = short[version]
        require(run["rows"] == 36 and run["original_reasons"]["repeat"] == 25 and
                run["final_diagnostic_plan_calls"] == calls and run["order_price_requests"] == 4 and
                run["entry_requests"] == 3 and run["reverse_requests"] == 1 and run["known_pairs"] == 0
                and run["approvals"] == 0 and run["public_request_count"] == 99, "sizing counts")
    for role in short["roles"]:
        require(role["id"] in role_yes and role["yes"] == short["original"]["role_yes"].get(role["id"], 0),
                "diagnostic vote")
    for component in ("coverage", "unwind", "risk"):
        require(Counter(r[component] for r in routes["cases"]) == Counter(packet["route"]["component_counts"][component]),
                "route role " + component)
    require(sum(r["entry_validated"] for r in routes["cases"]) == 1 and
            all(not r["approval"] and not r["synthetic"] for r in routes["cases"])
            and short["nominal_micro_usdc"] == 600000 and packet["route"]["realized_exits"] == 0
            and packet["route"]["previous_holds_preserved"] == 36, "sale inference")
    require(study["roadmap"]["step_one"] == [1, 4] and study["roadmap"]["verified_paper_closes"] == [0, 100],
            "progress")
    return {"archived_approvals": 11, "archived_reviews": 5073, "archived_fills": None,
            "diagnostic_requests": 4, "diagnostic_pairs": 0}


def coverage(packet):
    stock = data("operator/StockReview.json")
    for event in stock["events"]:
        for line in event["listings"]:
            line.pop("instrument_id")
    require(stock == packet["review"], "stock evidence")
    companies = [r for r in stock["events"] if r["listings"]]
    require(len(companies) == 22 and len({r["issuer"] for r in companies}) == 17 and
            sum(len(r["listings"]) for r in companies) == 26 and len(stock["events"]) == 24
            and sum(r["published_utc"] is not None for r in stock["events"]) == 5, "stock counts")
    require(Counter(r["stage"] for r in stock["stocks"]) ==
            {"investigate": 1, "risk_hold": 4, "archive": 6, "context": 9}
            and all(r["orders"] == 0 and len(r["checks"]) == 12 for r in stock["stocks"]), "stock stage")
    all_rows = data("../world33/operator/Listings.json")["rows"]
    require(len(all_rows) == 11624 and len({r["country"] for r in all_rows}) == 18 and
            sum(r["kind"] == "common" for r in all_rows) == 5627 and
            {r["country"] for r in all_rows if r["price_kind"] == "close"} == {"TW"}
            and not any(r["prior"] for r in all_rows if r["price_kind"] == "close"), "directory counts")
    return {"directory_rows": len(all_rows), "company_disclosures": len(companies),
            "stock_checks": sum(len(r["checks"]) for r in stock["stocks"]), "verified_current_pairs": 0}


def verify():
    packet, js, hashes = draft()
    return {"sha256": hashes, "stock": stocks(packet, js), "rotation": liquid_paths(packet),
            "crypto": crypto(packet), "coverage": coverage(packet),
            "target": {"year_one_cash_usd": 88000, "annual_gain_pct": 120,
                       "monthly_compound_pct": str(((D("2.2") ** (D(1)/12)-1)*100).quantize(D(".001")))}}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
