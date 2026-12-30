"""PIP-442: check the eight fixed PIP-388 ledgers used as PIP-433's 24h comparison."""
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEAS = HERE.parents[2] / "progress50" / "ideas"
HOUR = timedelta(hours=1)
END = datetime(2026, 12, 1, tzinfo=UTC)
KEYS = list(product(("full", "restart"), ("kucoin", "binance"), (0, 200)))
FIELDS = "decision symbol entry exit reason units buy sell debit credit net gross cap".split()


def fingerprint(sales):
    data = [[row[field] for field in FIELDS] for row in sales]
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def account(key, sales, reviews, original, comparison):
    window, feed, micro = key
    start = datetime(2025 if window == "full" else 2026, 8, 1, tzinfo=UTC)
    assert len(reviews) == (END - start).days * 4
    assert comparison["strategy"] == "PIP-388"
    assert not original["problem"] and all(D(original[f]) == 0 for f in
                                            ("missing", "unresolved", "outstanding_debit"))
    per_side = D(micro) / 1_000_000
    schedule = fingerprint(sales)
    cash = explicit_cash = ceiling = D(8)
    principal = proceeds = commission = fixed = price_effect = debit = credit = gross = D(0)
    counts = Counter()
    stops = index = 0
    previous_exit = start - HOUR
    for review_i, review in enumerate(reviews):
        t = start + review_i * 6 * HOUR
        assert datetime.fromisoformat(review["decision"]) == t
        status = review["status"]
        counts[status] += 1
        forced = ("blank" if not review["symbol"] else "busy" if t <= previous_exit
                  else "late" if t + 25 * HOUR >= END else None)
        assert status in ((forced,) if forced else ("bought", "open", "close"))
        if status != "bought":
            continue
        row = sales[index]
        index += 1
        assert row["decision"] == review["decision"] and row["symbol"] == review["symbol"]
        entry, exit_at = (datetime.fromisoformat(row[k]) for k in ("entry", "exit"))
        assert previous_exit < t and t + HOUR == entry <= exit_at <= entry + 24 * HOUR < END
        assert (exit_at - entry) % HOUR == timedelta()
        assert row["reason"] == ("stop" if exit_at < entry + 24 * HOUR else "time")
        previous_exit = exit_at
        stops += int(row["reason"] == "stop")
        units, buy, sell, paid, received, net, archived_gross = (
            D(row[f]) for f in "units buy sell debit credit net gross".split())
        assert min(units, buy, sell, received) > 0
        bought, sold = units * buy, units * sell
        assert D(".42") <= bought < paid <= D(row["cap"]) == min(D(".62"), cash / 10)
        assert paid == bought * D("1.001") + per_side
        assert received == sold * D(".999") - per_side
        assert received - paid == net
        charged = (bought + sold) / 1000
        refund = charged + 2 * per_side
        residual = archived_gross - (sold - bought)
        assert residual >= 0 and archived_gross == net + refund + residual
        # These adjustments accrue at the existing sale, never before purchase.
        cash += net
        explicit_cash += net + refund
        ceiling += net + refund + residual
        assert cash == D(row["settled"]) <= explicit_cash <= ceiling
        principal += bought
        proceeds += sold
        commission += charged
        fixed += 2 * per_side
        price_effect += residual
        debit += paid
        credit += received
        gross += archived_gross

    assert index == len(sales) and fingerprint(sales) == schedule
    assert counts["close"] == int(original["refused_close"])
    assert counts["open"] == int(original["refused_open"])
    assert cash == D(original["remaining_cash"]) == 8 + credit - debit
    assert explicit_cash == 8 + proceeds - principal == cash + commission + fixed
    assert ceiling == 8 + gross == explicit_cash + price_effect
    totals = dict(sales=index, stops=stops, cash=cash, gross=gross, cost=ceiling-cash)
    assert all(D(original[k]) == v for k, v in totals.items())
    totals.update(debit=debit, net=cash-8, fixed=fixed, other_cost=commission+price_effect,
                  daily=D(original["control"]), passive=D(original["passive"]))
    assert all(D(comparison[k]) == v for k, v in totals.items())
    return dict(window=window, feed=feed, micro=micro, hours=24, **totals,
                credit=credit, commission=commission, explicit=commission+fixed,
                explicit_cash=explicit_cash, price_effect=price_effect, gross_cash=ceiling,
                statuses=dict(counts), sales_sha256=schedule)


def build():
    hashes = {}

    def read(relative):
        path = IDEAS / relative
        hashes[relative] = sha256(path.read_bytes()).hexdigest()
        result = defaultdict(list)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("hours", "24") == "24":
                    result[row["window"], row["feed"], int(row["micro"])].append(row)
        assert set(result) == set(KEYS)
        return result

    sales, reviews, accounts, durations = map(read, (
        "round47/Sales.csv", "round47/Reviews.csv", "round47/Accounts.csv", "round61/Durations.csv"))
    cases = []
    for key in KEYS:
        original, = accounts[key]
        comparison, = durations[key]
        cases.append(account(key, sales[key], reviews[key], original, comparison))
    assert sum(c["sales"] for c in cases) == 678
    assert sum(sum(c["statuses"].values()) for c in cases) == 9744
    for feed, micro in product(("kucoin", "binance"), (0, 200)):
        full = sales["full", feed, micro]
        sub = [s for s in full if s["decision"] >= "2026-08-01T00:00Z"]
        assert fingerprint(sub) == fingerprint(sales["restart", feed, micro])
    # Perturb only copies. Even a single mismatched row or unresolved sale invalidates an account.
    key = ("full", "kucoin", 200)
    first, *tail = sales[key]
    bad_receipt = dict(first, credit=str(D(first["credit"]) + D("0.000000000001")))
    probes = {
        "changed_receipt": ([bad_receipt, *tail], accounts[key][0]),
        "changed_entry": ([dict(first, entry=first["decision"]), *tail], accounts[key][0]),
        "unresolved": (sales[key], dict(accounts[key][0], unresolved="1")),
        "missing_sale": (tail, accounts[key][0]),
    }
    for label, (test_rows, test_original) in probes.items():
        try:
            account(key, test_rows, reviews[key], test_original, durations[key][0])
        except AssertionError:
            continue
        raise AssertionError(f"Invalid record accepted: {label}")
    return dict(inputs_sha256=hashes, cases=cases, missing=0, unresolved=0, outstanding_debit="0",
                rejected_probes=list(probes),
                repeated_restart_sales=sum(c["sales"] for c in cases if c["window"] == "restart"))


def render():
    return json.dumps(build(), default=lambda x: format(x, "f"), indent=2) + "\n"


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Run with Python 3.12 and assertions enabled")
    assert render() == (HERE / "Result.json").read_text(encoding="utf-8")
    print("24h: 8 accounts, 678 sales and 9,744 reviews match the archives.")
