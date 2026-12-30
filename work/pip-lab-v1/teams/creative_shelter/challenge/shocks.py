"""PIP-171 defensive challenge. Local released settlement ledgers, integer microdollars."""
import csv
from datetime import UTC, date, datetime
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BTC = HERE / "../../replication20/common_clock"
HOLD = HERE / "../../hold_extension"
START, LOT, MIN, CENT = 8_000_000, 620_000, 420_000, 10_000
FEES = {"standard": 3_100, "stress": 6_200}
THRESHOLD = {"none": None, "early": 8_080_000, "delayed": 8_800_000}
HISTORIES = {("majors", ""): "broad", ("majors", "ZECUSDT"): "broad_without_ZEC",
             ("solana", ""): "solana"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def read_csv(path):
    with path.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def sources():
    seal = load(HERE / "Freeze.json")["sha256"]
    require(len(seal) == 7, "freeze membership")
    for name, expected in seal.items():
        require(digest(HERE / name) == expected, f"changed {name}")
    for name in ["Trades.csv", "Summary.json"]:
        require(digest(BTC / name) == load(BTC / "Receipt.json")["files"][name], name)
    for name in ["trades.csv", "cases.csv"]:
        require(digest(HOLD / name) == load(HOLD / "receipt.json")["sealed"]["files"][name]["sha256"], name)

    ledgers = {}
    expected = {}
    for row in load(BTC / "Summary.json")["windows"]:
        if row["rule"] == "sma" and row["case"] in FEES:
            require(not any(row[k] for k in ("open_final_lots", "missing_exits", "missing_days", "denied")),
                    "BTC incomplete history")
            require(row["fixed"] == FEES[row["case"]], "BTC fees")
            expected["BTC", row["case"]] = (row["closed"], row["ending"])
    for r in read_csv(BTC / "Trades.csv"):
        if r["rule"] != "sma" or r["case"] not in FEES:
            continue
        key = "BTC", r["case"]
        require(int(r["reserved"]) == LOT + 2 * FEES[r["case"]], "BTC principal")
        require(int(r["after_rate"]) - int(r["reserved"]) == int(r["net"]), "BTC net")
        ledgers.setdefault(key, []).append((date.fromisoformat(r["entry_date"]),
                                           date.fromisoformat(r["exit_date"]), LOT, int(r["net"]),
                                           int(r["balance_after"])))
    for name in ("cases.csv", "trades.csv"):
        for r in read_csv(HOLD / name):
            basket = HISTORIES.get((r["group"], r["omitted"]))
            if not basket or r["window"] != "full" or r["rule"] != "renew" or r["scenario"] not in FEES:
                continue
            key = basket, r["scenario"]
            if name == "cases.csv":
                require(not any(r[k] for k in ("unpriced_at", "open_entry", "open_stake")),
                        "incomplete renewal")
                require(key not in expected, "duplicate summary")
                expected[key] = (int(r["sales"]), int(r["cash"]))
            else:
                stake = int(r["stake"])
                require(int(r["paid"]) == stake + FEES[key[1]], "renewal fees")
                require(int(r["received"]) - int(r["paid"]) == int(r["net"]), "renewal net")
                ledgers.setdefault(key, []).append((datetime.fromtimestamp(int(r["entry"]), UTC),
                                                   datetime.fromtimestamp(int(r["exit"]), UTC),
                                                   stake, int(r["net"]), int(r["cash"])))
    require(set(expected) == set(ledgers) == {(h, c) for h in ["BTC", *HISTORIES.values()] for c in FEES},
            "case set")
    for key, sales in ledgers.items():
        require((len(sales), sales[-1][-1]) == expected[key], "released counts")
        cash, last = START, None
        for entry, exit_at, stake, net, total in sales:
            require((last is None or last < entry) and entry <= exit_at, "ordering")
            require(stake == principal(cash, FEES[key[1]], key[0] == "BTC"), "source stake")
            cash += net
            require(cash == total, "source settlement")
            last = exit_at
    return ledgers


def principal(growth, fee, fixed):
    budget = min(820_000, growth // 10)
    if fixed:
        return LOT if budget >= LOT + 2 * fee else 0
    stake = min(LOT, (budget - 2 * fee) // CENT * CENT)
    return stake if stake >= MIN else 0


def reserve(high, threshold):
    return 0 if threshold is None else max(0, high - threshold) // 2


def lot_loss(total, growth, fee, fixed):
    return total - LOT - 2 * fee if principal(growth, fee, fixed) == LOT else None


def boundary_tests():
    checks = []
    for cost, fee in FEES.items():
        full = 10 * (LOT + 2 * fee)
        minimum = 10 * (MIN + 2 * fee)
        safe = START + LOT + 2 * fee
        for fixed in (True, False):
            require(principal(full, fee, fixed) == LOT, "at cap")
            require(principal(full - 1, fee, fixed) == (0 if fixed else LOT - CENT), "below cap")
            require(lot_loss(safe, safe, fee, fixed) == START, "safe equality")
            require(lot_loss(safe - 1, safe - 1, fee, fixed) == START - 1, "safe shortfall")
            require(lot_loss(safe, full - 1, fee, fixed) is None, "inaccessible Core")
        require(principal(minimum, fee, False) == MIN, "minimum")
        require(principal(minimum - 1, fee, False) == 0, "minimum minus one")
        checks.append(dict(cost=cost, min_growth_62=full, min_growth_42=minimum, safe_total_62=safe))
    for arm, threshold in THRESHOLD.items():
        if threshold is None:
            require(reserve(100 * START, threshold) == 0, "no lock")
            continue
        require(reserve(threshold + 1, threshold) == 0, "round to zero")
        require(reserve(threshold + 2, threshold) == 1, "first lock")
        high = threshold + 2 * START
        require(reserve(high, threshold) == START, "Growth survival equality")
        require(reserve(high - 1, threshold) == START - 1, "Growth survival shortfall")
        checks.append(dict(arm=arm, high_to_lock_start=high))
    return checks


def run(history, cost, sales, arm):
    fee, fixed = FEES[cost], history == "BTC"
    core, growth, high = 0, START, START
    rows = []
    mismatch = None
    for n, (entry, exit_at, stake, net, total) in enumerate(sales, 1):
        allowed = principal(growth, fee, fixed)
        if allowed != stake:
            mismatch = dict(index=n, entry=entry.isoformat(), expected=stake, allowed=allowed)
            break
        require(stake + 2 * fee <= min(820_000, growth // 10), "historical cap")
        high = max(high, total)
        target = reserve(high, THRESHOLD[arm])
        transfer = target - core
        require(0 <= transfer <= max(net, 0) and core + transfer <= high - START, "unearned transfer")
        growth += net - transfer
        core += transfer
        require(growth + core == total and growth >= 0, "conservation")
        remaining = lot_loss(total, growth, fee, fixed)
        if remaining is not None:
            require(remaining >= core and remaining == lot_loss(total, total, fee, fixed),
                    "fixed loss changed by a transfer")
        rows.append(dict(history=history, cost=cost, arm=arm, sale=n, exit_utc=exit_at.isoformat(),
                         source_net=net, total=total, settled_high=high, transfer=transfer,
                         growth=growth, core=core, next_max_principal=principal(growth, fee, fixed),
                         after_lot_loss=remaining, after_growth_loss=core, after_shared_loss=0,
                         after_growth_loss_all_gains_bound=high - START, fresh_income=0, restart=0))
    def first(predicate):
        return next((r["exit_utc"] for r in rows if predicate(r)), None)
    eligible = [r for r in rows if r["after_lot_loss"] is not None]
    summary = dict(history=history, cost=cost, arm=arm, source_sales=len(sales), anchors=len(rows),
                   mismatch=mismatch, first_lock=first(lambda r: r["core"] > 0),
                   first_feasible_with_lock=first(lambda r: r["core"] > 0 and r["after_lot_loss"] is not None),
                   first_lot_preserves_start=first(lambda r: (r["after_lot_loss"] or 0) >= START),
                   eligible_62=len(eligible), infeasible_62=len(rows)-len(eligible),
                   lot_retains_start=sum(r["after_lot_loss"] >= START for r in eligible),
                   growth_retains_start=sum(r["after_growth_loss"] >= START for r in rows),
                   shared_retains_start=0, final=rows[-1] if mismatch is None else None)
    return summary, rows


def as_json(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("ascii")


def main():
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    require(sys.argv[1:] in ([], ["--seal"]), "usage: shocks.py [--seal]")
    checks = boundary_tests()
    ledgers = sources()
    summaries, all_rows = [], []
    for (history, cost), sales in ledgers.items():
        for arm in THRESHOLD:
            case, rows = run(history, cost, sales, arm)
            summaries.append(case)
            all_rows.extend(rows)
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(all_rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(all_rows)
    files = {"Anchors.csv": out.getvalue().encode("ascii"),
             "Results.json": as_json(dict(unit="microdollars", boundaries=checks, histories=summaries))}
    receipt = dict(unit="microdollars", cases=len(summaries), anchors=len(all_rows),
                   mismatches=[s for s in summaries if s["mismatch"] is not None],
                   sha256={name: sha256(data).hexdigest() for name, data in files.items()})
    for name in ["Freeze.json", "shocks.py"]:
        receipt["sha256"][name] = digest(HERE / name)
    files["Receipt.json"] = as_json(receipt)
    for name, data in files.items():
        path = HERE / name
        if not path.exists() and sys.argv[1:] == ["--seal"]:
            with path.open("xb") as f:
                f.write(data)
        require(path.read_bytes() == data, f"changed {name}")
    print(f"{len(summaries)} cases, {len(all_rows)} conditional shocks per type, "
          f"{len(receipt['mismatches'])} source stake disagreements. All files match.")


if __name__ == "__main__":
    main()
