"""PIP-277. Offline synthetic operating scenarios. Python 3.12, standard library."""
import argparse
import csv
import io
import json
from fractions import Fraction as Q
from itertools import product
from math import ceil, floor
from pathlib import Path
from functools import lru_cache

HERE = Path(__file__).resolve().parent
OFFERS = ("none", "P", "F", "R", "PF", "PR", "FR", "PFR")
SCENARIOS = ("base", "adverse", "adverseP", "adverseF", "adverseR")
VOLUMES = (600, 1000, 2500, 5000)
# setup outlay, setup hours, monthly outlay, monthly hours
OVERHEAD = {"P": (250, 8, 45, 2), "F": (180, 12, 65, 3), "R": (300, 6, 60, 2)}
HOUR = 40
GOAL = 4000
CAP = 40


def terms(scenario):
    assert scenario in SCENARIOS
    def weak(key):
        return scenario in ("adverse", "adverse" + key)
    return {
        "saving": Q(1 if weak("P") else 3),
        "damage": Q("0.80" if weak("P") else "0.12"),
        "switch": Q("0.08" if weak("F") else "0.20"),
        "cancel": Q("0.04" if weak("F") else "0.10"),
        "loss": Q("0.03" if weak("F") else "0.005"),
        "sell": Q("0.40" if weak("R") else "0.70"),
        "displace": Q("0.50" if weak("R") else "0.15"),
    }


def ledger(offer, scenario, orders):
    """One reference shop and one changed shop. Refunds lag one month and outlet sales two."""
    assert offer in OFFERS and orders >= 0
    t = terms(scenario)
    n = Q(orders)
    r0 = n * Q("0.12")
    k0 = n - r0
    returns_due = r0
    outlet_due = Q(0)
    for month in range(1, 17):
        running = month > 1
        p, f, r = (running and key in offer for key in "PFR")
        ix = 2 if running else 0
        outlay, fixed_h = (sum(OVERHEAD[k][i] for k in "PFR" if k in offer)
                           for i in (ix, ix + 1))
        corrected = f * r0 * t["switch"]
        declined = f * r0 * t["cancel"]
        lost = f * k0 * t["loss"]
        # The sale of a returned unit takes place after grading, never in advance.
        outlet_sales = outlet_due * t["sell"]
        displaced = outlet_sales * t["displace"]
        unsold = outlet_due - outlet_sales
        kept = k0 - lost + corrected - displaced
        future_returns = r0 - corrected - declined
        shipped = kept + future_returns
        repacked = p * shipped * Q("0.35")
        inquiries = f * n * Q("0.15")
        held = r * returns_due * Q("0.60") if month >= 3 else Q(0)
        assert 0 <= kept and 0 <= future_returns and 0 <= shipped <= n
        assert n - shipped == lost + declined + displaced
        assert 0 <= held <= returns_due and repacked <= shipped

        avoided = r0 - returns_due
        saved_freight = repacked * t["saving"]
        refund_reduction = 60 * avoided
        resale_receipts = 36 * outlet_sales
        gross = saved_freight + refund_reduction + resale_receipts
        missed_receipts = 60 * (n - shipped)
        avoided_expenses = 33 * (n - shipped) + 8 * avoided
        liquidation_shortfall = 6 * (avoided + held - unsold)
        packing = repacked * Q("0.30")
        outlet_expenses = 14 * outlet_sales
        set_aside = t["damage"] * repacked + 2 * outlet_sales
        before_time = (gross - missed_receipts + avoided_expenses - liquidation_shortfall
                       - packing - outlet_expenses - set_aside - outlay)
        hours = fixed_h + repacked / 120 + inquiries / 40 + held / 20
        net = before_time - HOUR * hours
        # Direct accounting identity against an unchanged mature monthly reference.
        reference = 27*n - 62*r0
        changed = (27*shipped - 68*returns_due + 6*(returns_due - held + unsold)
                   + 20*outlet_sales + saved_freight - packing - t["damage"]*repacked - outlay)
        assert changed - reference == before_time
        yield {
            "month": month, "corrected": corrected, "declined": declined, "lostKept": lost,
            "displaced": displaced, "shipped": shipped, "kept": kept,
            "futureReturns": future_returns, "refunded": returns_due,
            "held": held, "resold": outlet_sales, "lateLiquidation": unsold,
            "repacked": repacked, "inquiries": inquiries, "freightReduction": saved_freight,
            "refundReduction": refund_reduction, "resaleReceipts": resale_receipts,
            "grossPositiveItems": gross, "lostSales": missed_receipts,
            "avoidedExpenses": avoided_expenses, "liquidationShortfall": liquidation_shortfall,
            "extraPacking": packing, "resaleExpenses": outlet_expenses, "reserves": set_aside,
            "newOverhead": outlay, "beforeTime": before_time, "hours": hours,
            "timeCharge": HOUR * hours, "net": net,
        }
        returns_due = future_returns
        outlet_due = held


def measure(rows):
    def first_year(key):
        return sum(row[key] for row in rows[:12])
    assert all(row["net"] == rows[-1]["net"] for row in rows[3:])
    return {
        "year1GrossPositive": first_year("grossPositiveItems"),
        "year1BeforeTime": first_year("beforeTime"),
        "year1Hours": first_year("hours"),
        "year1Net": first_year("net"),
        "matureBeforeTime": rows[-1]["beforeTime"],
        "matureNet": rows[-1]["net"],
        "peakHours": max(row["hours"] for row in rows),
        "worstNet": min(row["net"] for row in rows),
        "losses": sum(row["net"] < 0 for row in rows),
        "hits": sum(row["net"] >= GOAL for row in rows),
        "net16": sum(row["net"] for row in rows),
    }


@lru_cache(None)
def thresholds(offer, scenario):
    # Each monetary outcome and each month's time is affine in baseline monthly orders.
    zero, one = (list(ledger(offer, scenario, n)) for n in (0, 1))
    a, b = measure(zero), measure(one)
    def minimum(key, target):
        slope = b[key] - a[key]
        return ceil((target - a[key]) / slope) if slope > 0 else None
    first = minimum("year1Net", 12 * GOAL)
    steady = minimum("matureNet", GOAL)
    ceilings = [floor((CAP - z["hours"]) / (u["hours"] - z["hours"]))
                for z, u in zip(zero, one) if u["hours"] > z["hours"]]
    maximum = min(ceilings, default=None)
    assert max(z["hours"] for z in zero) <= CAP
    required = max(first, steady) if None not in (first, steady) else None
    if required is not None and maximum is not None and maximum < required:
        required = None
    return {"year1MinOrders": first, "matureMinOrders": steady,
            "maxOrdersAt40h": maximum, "requiredOrders": required}


def rounded(value, digits=2):
    return float(round(value, digits)) if isinstance(value, Q) else value


def export():
    cases = []
    timeline = io.StringIO(newline="")
    writer = None
    for offer, scenario, orders in product(OFFERS, SCENARIOS, VOLUMES):
        ident = {"offer": offer, "scenario": scenario, "orders": orders}
        rows = list(ledger(offer, scenario, orders))
        stats = measure(rows)
        row = ident | {k: rounded(v, 6 if k.endswith("Hours") else 2) for k, v in stats.items()}
        cases.append(row | thresholds(offer, scenario))
        for month in rows:
            record = ident | {k: rounded(v, 8) for k, v in month.items()}
            if writer is None:
                writer = csv.DictWriter(timeline, fieldnames=list(record), lineterminator="\n")
                writer.writeheader()
            writer.writerow(record)
    return {"Cases.json": json.dumps(cases, indent=2) + "\n", "Monthly.csv": timeline.getvalue()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true", help="Write initial evidence once. Never overwrites.")
    args = parser.parse_args()
    for name, content in export().items():
        path = HERE / name
        if args.create:
            with path.open("xb") as handle:
                handle.write(content.encode("utf-8"))
        assert path.read_bytes() == content.encode("utf-8"), name
        print(name, "verified")
