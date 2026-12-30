"""Independent checks of reported endpoints. No study code or account access."""
from collections import Counter
from decimal import Decimal, DecimalException
from itertools import product
import re


def need(ok):
    if not ok:
        raise ValueError("inconsistent report or monetary denomination")


def whole(n):
    need(type(n) is int and n >= 0)
    return n


def usd(x):
    need(type(x) is str and re.fullmatch(r"-?(?:0|[1-9][0-9]*)\.[0-9]{2}", x))
    return Decimal(x)


def number(x):
    need(type(x) in (int, float))
    value = Decimal(str(x))
    need(value.is_finite() and value.as_tuple().exponent >= -6)
    return value


def index(rows, fields, expected):
    # Require each combination exactly once, including cash and failed paths.
    result = {tuple(row[f] for f in fields): row for row in rows}
    need(set(result) == expected and len(result) == len(rows))
    return result


def stocks(data):
    a = data["assumptions"]
    need(a["currency"] == "USD" and a["fractional_access_confirmed"] is False and
         whole(a["borrowed"]) == whole(a["withdrawals"]) == 0)
    books = data["accounts"]
    need(set(books) == {"40000", "8"})
    n = 0
    for initial, scenarios in books.items():
        need(set(scenarios) == {"standard", "standard_early", "standard_late", "stress"} |
             ({"fractional"} if initial == "8" else set()))
        for case, policies in scenarios.items():
            need(set(policies) == {"cash", "strategy", "equal", "spy"})
            for kind, r in policies.items():
                n += 1
                end = number(r["cash"])
                need(end >= 0 and end - Decimal(initial) == number(r["net"]) and number(r["fees"]) >= 0)
                need(whole(r["months"]) == {"standard_early":60, "standard_late":66}.get(case, 126))
                need(whole(r["buys"])+whole(r["sales"]) == whole(r["simulated_fills"]))
                if kind == "cash" or initial == "8" and case != "fractional":
                    need(end == Decimal(initial) and r["simulated_fills"] == r["fees"] == 0)
    need(n == data["checks"]["cases"])
    return dict(rows=n, reported=n, withheld=0, unit="USD",
                strategy_standard={k:str(v["standard"]["strategy"]["cash"]) for k,v in books.items()},
                fractional_eight_sensitivity=str(books["8"]["fractional"]["strategy"]["cash"]),
                limitation="Terminal adjusted-price simulations. Fractional access and monthly withdrawals are unverified.")


def crypto(data):
    grid = set(product(("8.00", "40000.00"), ("Long", "Late"), ("Base", "Stress"),
                       ("Quiet", "Loud", "Fixed", "Hold", "Cash")))
    rows = index(data["cases"], ("budget_usd", "span", "cost", "strategy"), grid)
    states = Counter()
    need("USDT" in data["source"])
    for (budget, span, _, policy), r in rows.items():
        expected = ("cash_only" if policy == "Cash" else "unfunded" if budget == "8.00" else
                    "withheld" if span == "Long" and policy == "Quiet" else "settled")
        need(r["status"] == expected and whole(r["months"]) == (83 if span == "Long" else 35))
        states[expected] += 1
        need(whole(r["simulated_fills"]) == 2*whole(r["completed_sales"])+whole(r["open_positions"]))
        if expected == "withheld":
            need(all(r[k] is None for k in ("end_usd", "net_usd", "monthly_net_usd", "fees_usd")))
            need(r["open_positions"] == len(r["open_assets"]) == 3 and
                 r["blocked_reason"] == "volume" and r["completed_months"] < r["months"])
        else:
            need(r["open_positions"] == 0 and r["completed_months"] == r["months"])
            need(usd(r["end_usd"]) == usd(budget)+usd(r["net_usd"]) and
                 usd(r["end_usd"]) >= 0 and usd(r["fees_usd"]) >= 0)
            if expected in ("unfunded", "cash_only"):
                need(r["end_usd"] == budget and r["simulated_fills"] == 0)
    need(sum(x["simulated_fills"] for x in rows.values()) == data["simulated_fills"])
    need(states["withheld"] == data["coverage"]["withheld_paths"])
    return dict(rows=len(rows), reported=len(rows)-states["withheld"], withheld=states["withheld"],
                states=dict(states), unit="USD under USDT parity",
                quiet_40000={span:rows["40000.00", span, "Base", "Quiet"]["end_usd"] for span in ("Long","Late")},
                limitation="The two long Quiet paths stop with open positions. A later restart cannot supply their missing balance.")


def property_cases(data):
    a = data["assumptions"]
    need(data["study"] == "VNQ" and data["actual_eligibility"] is None and a["cases_overlap"] is True
         and a["units"] == "integer cents" and a["currency"] == "USD" and a["sales_are_simulated"] is True
         and whole(a["target_monthly_cents"]) == 400000)
    periods = ["full","early","late","full_without_best","2026-H1"]+[str(y) for y in range(2015, 2026)]
    grid = set(product((4000000,), (5, 20), periods)) | {(800, 5, "full"), (800, 20, "full")}
    rows = index(data["cases"], ("budget_cents","fee_bps","window"), grid)
    omitted = 0
    for (budget, bps, window), r in rows.items():
        need(whole(budget) and whole(bps) and r["eligible_model"] is (budget >= whole(r["minimum_debit_cents"])))
        if budget == 800:
            need(not r["eligible_model"] and all(r[k] is None for k in
                 ("entry","hold","target","limit_end_cents","limit_every_cents")))
            omitted += 1
            continue
        need(r["eligible_model"] and sum(whole(r["entry"][key]) for key in
             ("gross_cents","fee_cents","idle_cents")) == budget)
        hold, pay = r["hold"], r["target"]
        need(type(hold["net_cents"]) is int and whole(hold["ending_cents"]) == budget+hold["net_cents"])
        need(whole(pay["paid_cents"]) == whole(pay["paid_months"])*a["target_monthly_cents"])
        need(pay["paid_months"] <= whole(r["months"]) and
             (pay["first_miss"] is None) == (pay["paid_months"] == r["months"]))
        whole(pay["ending_cents"])
    primary = rows[4000000,5,"full"]
    return dict(rows=len(rows), reported=len(rows)-omitted, withheld=omitted, unit="USD cents",
                full_base_hold_cents=primary["hold"]["ending_cents"],
                full_base_residual_cents=primary["target"]["ending_cents"],
                full_base_disbursed_cents=primary["target"]["paid_cents"],
                limitation="The two $8 rows are ineligible. Hold and payout paths use separate openings. Paid amounts include capital.")


def combined(data):
    grid = set(product((8,40000), ("2020-01","2024-01"), ("Base","Stress"),
                       ("Guard","Monthly","Lock","Stop","Hold","Cash")))
    rows = index(data["cases"], ("budget_usd","start","cost","policy"), grid)
    need(whole(data["coverage"]["actual_trades"]) == 0 and "USDT parity" in data["assumptions"]["limits"])
    for (initial, start, cost, policy), r in rows.items():
        need(r["status"] == "modeled" and r["end"] == "2026-06" and r["months"] == (78 if start=="2020-01" else 30))
        need(whole(r["missing"]) == 0 and whole(r["simulated_buys"]) == whole(r["simulated_sales"]))
        end = usd(r["terminal_usd"])
        need(end == whole(initial)+usd(r["net_usd"]) == usd(r["core_usd"])+usd(r["outside_core_usd"]))
        need(min(end, usd(r["core_usd"]), usd(r["outside_core_usd"]), usd(r["fees_usd"])) >= 0
             and usd(r["withdrawals_usd"]) == 0)
        if policy == "Cash" or initial == 8:
            need(initial == end and r["simulated_buys"] == 0)
    return dict(rows=len(rows), reported=len(rows), withheld=0, unit="USD under USDT parity",
                guard_40000={start:rows[40000,start,"Base","Guard"]["terminal_usd"]
                             for start in ("2020-01","2024-01")},
                limitation="Core and outside core are parts of one terminal value. No modeled withdrawals. Restarts overlap.")


def proof(name, report):
    readers = {"stocks":stocks, "crypto":crypto, "property":property_cases, "combined":combined}
    if name == "spot" and report is None:
        return dict(name=name, status="pending", reported=None, spendable=None)
    try:
        need(type(report) is dict and report["research_only"] is True and whole(report["orders"]) == 0)
        summary = readers[name](report)
    except (KeyError, TypeError, DecimalException, IndexError, OverflowError) as exc:
        raise ValueError("incomplete or invalid study") from exc
    return dict(summary, name=name, status="reviewed", spendable=None, additive=False, orders=0)
