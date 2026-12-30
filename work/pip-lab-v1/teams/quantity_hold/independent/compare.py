"""Compare sealed results after both independent receipts have been written."""
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal as D, getcontext
from hashlib import sha256
from pathlib import Path
import argparse
import json
import sys


HERE = Path(__file__).resolve().parent
getcontext().prec = 100
TOLERANCE = D("1E-10")
PASSIVE_SKIP = "reviews signals missed_entry missed_history busy late rejected_close rejected_open".split()
MONEY = "cash net closed_net settled_dd marked_dd no_best".split()
FIELDS = "cash net closed_net settled_dd marked_dd missing_marks wins stops missed_history missed_entry reviews signals busy late rejected_close rejected_open unresolved sales".split()


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def decode(path):
    return json.loads(path.read_bytes(), parse_float=D)


def number(n):
    return D(str(n))


def now():
    return datetime.now(UTC).isoformat()


def demand(ok, description):
    if not ok:
        raise ValueError(description)


def save(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(obj, out, sort_keys=True, indent=2, default=str)
        out.write("\n")


class Comparison:
    def __init__(self):
        self.discrepancies = []
        self.counter = Counter()
        self.largest = D(0)

    def match(self, tag, left, right, amount=False):
        if amount and left is not None and right is not None:
            delta = abs(number(left) - number(right))
            self.largest = max(delta, self.largest)
            ok = delta <= TOLERANCE
            self.counter["amounts"] += 1
        else:
            ok = type(left) is type(right) and left == right
            self.counter["discrete"] += 1
        if not ok:
            self.discrepancies.append({"field": tag, "replica": left, "other": right})

    def account(self, name, original, other, rerank=False):
        self.counter["rerank" if rerank else "accounts"] += 1
        passive = name.endswith("/sol")
        for key in FIELDS:
            if key == "sales" or (passive and key in PASSIVE_SKIP):
                continue
            self.match(name + "/" + key, original[key], other[key], key in MONEY)
        self.match(name + "/sale_count", len(original["sales"]), len(other["sales"]))
        for i, (l, r) in enumerate(zip(original["sales"], other["sales"])):
            self.counter["paired_sales"] += 1
            tag = f"{name}/sales/{i}/"
            self.match(tag + "columns", len(l), len(r))
            for j, (x, y) in enumerate(zip(l, r)):
                self.match(tag + str(j), x, y, j >= 5)
        if not (passive or rerank):
            for key in ["best_d", "best_asset", "no_best"]:
                self.match(name + "/" + key, original[key], other[key], key in MONEY)
            l, r = original["rerank"], other["rerank"]
            self.match(name + "/rerank_applicable", l is not None, r is not None)
            if l is not None and r is not None:
                self.account(name + "/rerank", l, r, True)


def reconcile(record):
    previous = D(8)
    peak = D(8)
    dd = D(0)
    debit_total = D(0)
    credit_total = D(0)
    below_cap = D(0)
    previous_sale = -1
    summed = D(0)
    for d, coin, e, x, why, q, p, s, outflow, inflow, gain, ending in record["sales"]:
        q, p, s, outflow, inflow, gain, ending = map(number, (q, p, s, outflow, inflow, gain, ending))
        demand(d > previous_sale and e == d + 3600 and x >= e, "chronology")
        demand(why in ("stop", "time") and coin, "missing reason")
        cap = min(D(".62"), previous / 10)
        demand(D(".42") - TOLERANCE <= q * p and outflow <= cap + TOLERANCE, "principal or cap")
        demand(abs(outflow - q * p * D("1.001")) <= TOLERANCE, "debit")
        demand(abs(inflow - q * s * D(".999")) <= TOLERANCE, "credit")
        demand(abs(gain - (inflow - outflow)) <= TOLERANCE, "net")
        demand(abs(ending - previous - gain) <= TOLERANCE, "balance")
        below_cap += cap - outflow
        previous = ending
        previous_sale = x
        peak = max(ending, peak)
        dd = max(peak - ending, dd)
        summed += gain
        debit_total += outflow
        credit_total += inflow
    demand(abs(number(record["settled_dd"]) - dd) <= TOLERANCE, "drawdown")
    demand(abs(number(record["closed_net"]) - summed) <= TOLERANCE, "cumulative result")
    if record["unresolved"] is not None:
        demand(record["net"] is None and record["cash"] is None, "terminal balance on unresolved position")
    else:
        demand(abs(number(record["net"]) - summed) <= TOLERANCE, "terminal profit")
        demand(abs(number(record["cash"]) - previous) <= TOLERANCE, "terminal balance")
    return dict(sales=len(record["sales"]), closed_debits=debit_total, closed_credits=credit_total,
                cumulative_unspent_ticket_cap=below_cap, closed_net=summed,
                terminal_cash=record["cash"], frozen_at=record["unresolved"])


def bridge(lot, frac):
    def by_id(record):
        entries = {(r[0], r[1]): r for r in record["sales"]}
        demand(len(entries) == len(record["sales"]), "duplicate entry")
        return entries

    def total(index, ids):
        return sum((number(index[key][10]) for key in sorted(ids)), D(0))

    if any(record["cash"] is None for record in (lot, frac)):
        return None
    a, b = by_id(lot), by_id(frac)
    common = a.keys() & b.keys()
    a_only = a.keys() - b.keys()
    b_only = b.keys() - a.keys()
    demand(all(a[t][2:5] == b[t][2:5] and a[t][6:8] == b[t][6:8] for t in common),
           "same decision should have same prices and sale time")
    sizing = total(a, common) - total(b, common)
    timing = total(a, a_only) - total(b, b_only)
    gap = number(lot["cash"]) - number(frac["cash"])
    demand(abs((sizing + timing) - gap) <= TOLERANCE, "unexplained balance difference")
    return dict(shared_entries=len(common), lot_only_entries=len(a_only), fraction_only_entries=len(b_only),
                lot_only_net=total(a, a_only), fraction_only_net=total(b, b_only),
                shared_net_difference=sizing, unshared_net_difference=timing,
                lot_minus_fraction_terminal=gap)


def main():
    demand(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    cli = argparse.ArgumentParser()
    cli.add_argument("--original", default="original")
    cli.add_argument("--other", type=Path, required=True)
    cli.add_argument("--receipt", type=Path, required=True)
    cli.add_argument("--report", default="Agreement.json")
    args = cli.parse_args()
    demand(args.original.isidentifier() and Path(args.report).name == args.report, "bad output label")
    directory = HERE / args.original
    orig = directory / "Replica.json"
    checked = directory / "Receipt.json"
    demand(checked.is_file() and args.receipt.is_file(), "both receipts required")
    demand(decode(checked)["outputs"][orig.name] == fingerprint(orig), "independent results changed")
    original = decode(orig)
    other = decode(args.other)
    demand(set(original) == set(other) and len(original) == 54, "wrong accounts")
    comp = Comparison()
    accounting = {}
    effects = {}
    for name, baseline in original.items():
        comp.account(name, baseline, other[name])
        accounting[name] = reconcile(baseline)
        if baseline.get("rerank") is not None:
            accounting[name + "/rerank"] = reconcile(baseline["rerank"])
        if name.endswith("/lot"):
            effects[name] = bridge(baseline, original[name[:-3] + "frac"])
    report = dict(at=now(), checked=comp.counter, discrepancies=comp.discrepancies,
                  largest_absolute_difference=comp.largest, tolerance=TOLERANCE,
                  independent_receipt=fingerprint(checked), independent=fingerprint(orig),
                  other_receipt=fingerprint(args.receipt), other=fingerprint(args.other),
                  compare_code=fingerprint(Path(__file__)), settlement_audit=accounting, decomposition=effects)
    save(directory / args.report, report)
    print(dict(comp.counter), "discrepancies", len(comp.discrepancies))
    demand(not comp.discrepancies, "comparison failed, see report")


if __name__ == "__main__":
    main()
