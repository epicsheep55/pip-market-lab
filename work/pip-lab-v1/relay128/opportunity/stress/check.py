"""PIP-442. Compare the two archived charge settings without pricing a single order."""
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEAS = HERE.parents[2] / "progress50" / "ideas"
SIDE = D("0.0002")
RATE = D("0.001")
KEY = ("window", "feed", "micro")
CASES = list(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def group(rows, fields):
    result = defaultdict(list)
    for row in rows:
        result[tuple(row[k] for k in fields)].append(row)
    return result


def cashflow(rows, account, duration, hours, side):
    """Verify charges independently of the gross and cost summary."""
    funds = D(8)
    commissions = adjusted = gross = debits = D(0)
    previous = None
    for row in rows:
        decision, entry, end = (datetime.fromisoformat(row[k]) for k in ("decision", "entry", "exit"))
        require(previous is None or previous < decision, "overlapping position")
        require(entry == decision + timedelta(hours=1), "wrong entry lag")
        scheduled = entry + timedelta(hours=hours)
        require((row["reason"] == "time" and end == scheduled) or
                (row["reason"] == "stop" and entry <= end < scheduled), "wrong exit path")
        previous = end
        units, buy, sell, debit, credit, cap = (D(row[k]) for k in
            ("units", "buy", "sell", "debit", "credit", "cap"))
        purchase, sale = units * buy, units * sell
        require(units > 0 and purchase >= D(".42") and sale > 0, "invalid lot")
        require(debit == purchase * (1 + RATE) + side and
                credit == sale * (1 - RATE) - side, "leg charges")
        require(debit <= cap == min(D(".62"), funds / 10), "purchase cap")
        require(credit - debit == D(row["net"]), "net mismatch")
        funds += credit - debit
        require(funds == D(row["settled"]), "settlement")
        commissions += (purchase + sale) * RATE
        adjusted += sale - purchase
        gross += D(row["gross"])
        debits += debit
    fixed = len(rows) * 2 * side
    explicit = commissions + fixed
    require(funds == 8 + adjusted - explicit, "explicit expense bridge")
    require(all(D(account[k]) == 0 for k in ("missing", "unresolved", "outstanding_debit"))
            and not account["problem"], "incomplete history")
    checks = {"sales": len(rows), "stops": sum(t["reason"] == "stop" for t in rows),
              "cash": funds, "gross": gross, "cost": gross + 8 - funds}
    for k, value in checks.items():
        require(D(account[k]) == D(duration[k]) == value, k)
    require(D(duration["debit"]) == debits and D(duration["fixed"]) == fixed, "turnover")
    return {"cash": funds, "fixed": fixed, "commission": commissions, "explicit": explicit,
            "adjusted": adjusted, "gross": gross, "price_effect": gross - adjusted}


def paired(rows, stressed):
    identity = ("decision", "symbol", "entry", "exit", "reason", "buy", "sell", "cap")
    residual = D(0)
    smaller = 0
    changed_stops = []
    for a, b in zip(rows, stressed, strict=True):
        require(all(a[k] == b[k] for k in identity), "sale path mismatch")
        change = D(b["units"]) - D(a["units"])
        cap_binds = D(a["debit"]) + SIDE > D(b["cap"])
        require(change <= 0 and (change < 0) == cap_binds, "unexpected quantity change")
        contribution = change * (D(a["sell"]) - D(a["buy"]))
        residual += contribution
        smaller += int(change < 0)
        if change and a["reason"] == "stop":
            changed_stops.append({"decision": a["decision"], "symbol": a["symbol"],
                                  "exit": a["exit"], "base_units": a["units"],
                                  "extra_units": b["units"], "residual": contribution})
    return smaller, residual, changed_stops


def calculate():
    pins = {}

    def read(number, name):
        path = IDEAS / f"round{number}" / f"{name}.csv"
        raw = path.read_bytes()
        pins[path.relative_to(IDEAS).as_posix()] = hashlib.sha256(raw).hexdigest()
        return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))

    durations = group(read(61, "Durations"), ("hours",) + KEY)
    require(len(durations) == 24, "comparison coverage")
    pairs = []
    for hours, number in ((24, 47), (48, 61), (72, 59)):
        reviews, sales, accounts = (group(read(number, name), KEY)
                                    for name in ("Reviews", "Sales", "Accounts"))
        require(set(reviews) == set(sales) == set(accounts) == set(CASES), "fee coverage")
        for window, feed, _ in CASES[::2]:
            low, high = (window, feed, "0"), (window, feed, "200")
            review_fields = ("decision", "symbol", "status")
            for a, b in zip(reviews[low], reviews[high], strict=True):
                require(all(a[k] == b[k] for k in review_fields), "review status mismatch")
            counts = Counter(r["status"] for r in reviews[low])
            require(counts.total() == 4 * (487 if window == "full" else 122), "review coverage")
            funded = [(r["decision"], r["symbol"]) for r in reviews[low] if r["status"] == "bought"]
            require(funded == [(r["decision"], r["symbol"]) for r in sales[low]], "funded events")
            smaller, residual, stops = paired(sales[low], sales[high])
            states = []
            for key, fee in ((low, D(0)), (high, SIDE)):
                [account] = accounts[key]
                [duration] = durations[(str(hours),) + key]
                states.append(cashflow(sales[key], account, duration, hours, fee))
            base, extra = states
            delta = {k: extra[k] - base[k] for k in base}
            require(delta["cash"] == residual - delta["explicit"], "unexplained cash")
            require(residual == delta["adjusted"] == delta["gross"] - delta["price_effect"],
                    "quantity effect")
            pairs.append({"hours": hours, "window": window, "feed": feed,
                          "review_counts": dict(sorted(counts.items())), "event_pairs": len(funded),
                          "same_quantity": len(funded) - smaller, "smaller_quantity": smaller,
                          "stop_pairs": int(accounts[low][0]["stops"]), "resized_stops": stops,
                          "base_explicit": base["explicit"], "extra_explicit": extra["explicit"],
                          "delta": delta, "quantity_residual": residual})
    totals = {key: sum(p[key] for p in pairs) for key in
              ("event_pairs", "same_quantity", "smaller_quantity", "stop_pairs")}
    totals.update(review_pairs=sum(sum(p["review_counts"].values()) for p in pairs),
                  resized_stop_pairs=sum(len(p["resized_stops"]) for p in pairs),
                  positive_residuals=sum(p["quantity_residual"] > 0 for p in pairs),
                  negative_residuals=sum(p["quantity_residual"] < 0 for p in pairs))
    return {
        "study": "PIP-442 stress attribution, 30 December 2026 UTC",
        "scope": "Overlapping PIP-433 ledger comparisons only. Counts are paired rows, not independent observations.",
        "units": "USD. Each delta is extra minus base. Expenses have a positive sign when they increase.",
        "identity": "Cash change equals quantity residual minus change in commissions and fixed fees. Adjusted profit uses the archived buy and sell prices before explicit charges. Price effect equals gross minus adjusted profit.",
        "decision": "All schedules, stop hours, exit reasons and adjusted prices match. The extra purchase fee would exceed the cap on each reduced lot. No account holds units constant throughout. Explicit expenses alone do not explain the cash changes.",
        "limits": "The recorded hourly stop path is compared without replaying intrahour prices. No new sale, fill or trade authority.",
        "disproof": "Reject schedule matching on any changed review, funded event, price, sale hour or reason. Reject attribution on an unmatched size reduction, missed cash flow or nonzero reconciliation error. A zero residual would support an expense-only gap for that account.",
        "next_test": "Compare credited commissions and fixed fees on each setting's own retained sales, keeping its actual quantities.",
        "totals": totals, "pairs": pairs, "sha256_relative_to_progress50_ideas": pins,
    }


def render():
    return json.dumps(calculate(), indent=2, ensure_ascii=False, default=lambda d: format(d, "f")) + "\n"


if __name__ == "__main__":
    require(render() == (HERE / "Result.json").read_text(encoding="utf-8"), "receipt mismatch")
    print("PIP-442 stress attribution reconciled")
