"""Read only the sealed schedules. Reuse the prior weekly ledger unchanged."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

from freeze import BASE, HERE, STRATEGIES, digest, require

OLD = HERE.parents[1] / "round5" / "calculator"
sys.path.insert(0, str(OLD))
import replay as r
from replay import c

LOCKS = {
    HERE / "Frozen.json": "98eff22137d5e6b2c305e98dfeff6df43cc3c78d007f404b3acfe2027ad973af",
    OLD / "replay.py": "0ba543957918903dc316937c9ed66da9c8c4888a21cd5322abf40ecf7b07f063",
    OLD / "Accounts.csv": "e6c1e5a369c0dc6331c27e0408c57cff79d0be33dce10c194332432b30915f0d",
    OLD / "Sales.csv": "821cc2fca4fd0c375f62f3a69b01c954b66dc04860123d913a98a11243e60849",
}
# Evidence lead's completed duplicate check, using non-empty (decision, symbol) pairs.
APPROVED = {"confirmed": "d8e560ee4a1f3cfaddd316827012f8980884f087930cce25f5cb9163a43b9425",
            "plurality": "1f65f9aa72a4909ac99cc2ebed93fd012928da0eae99bef9318bc1b736750baa"}


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def frozen():
    for path, pin in LOCKS.items():
        require(digest(path) == pin, "frozen control or input changed")
    receipt = json.loads((HERE / "Frozen.json").read_bytes())
    for name, pin in receipt["inputs"].items():
        require(digest(BASE / name) == pin, "raw input changed")
    for name, field in (("freeze.py", "freeze_sha256"), ("Choices.csv", "choices_sha256"),
                        ("Later.csv", "later_sha256")):
        require(digest(HERE / name) == receipt[field], "frozen file changed")
    choices = read(HERE / "Choices.csv")
    index = {x["decision_utc"]: x for x in choices}
    require(len(index) == len(choices) == 3584, "missing or duplicate review")
    for name, pin in APPROVED.items():
        seq = ",".join(x[name] for x in choices if x["period"] == "later")
        require(hashlib.sha256(seq.encode()).hexdigest() == pin, "unreviewed schedule")
    return index


def same_history(index, tapes):
    # Confirm that reusing historical controls is justified by every raw appointment.
    directions = {}
    for period in ("early", "later"):
        start, end = r.PERIODS[period]
        for hour, direction, ranked in r.build(tapes[period], start, end):
            t = r.stamp(period, hour)
            weekly = ranked[0].symbol if ranked and ranked[0].weekly_ok else ""
            require(index[t]["period"] == period and index[t]["weekly"] == weekly, "weekly decision mismatch")
            directions[t] = direction
    require(len(directions) == 3584, "incomplete control history")
    return directions


def hour(period, instant):
    base = datetime.fromisoformat(r.stamp(period, 0))
    elapsed = int((datetime.fromisoformat(instant) - base).total_seconds())
    require(elapsed % 3600 == 0, "invalid control time")
    return elapsed // 3600


def controls(index):
    previous = [dict(row, strategy="weekly") for row in read(OLD / "Accounts.csv") if row["strategy"] == "usual"]
    sales = [dict(row, strategy="weekly") for row in read(OLD / "Sales.csv") if row["strategy"] == "usual"]
    ledger = defaultdict(list)
    for t in sales:
        p, fee = t["period"], int(t["micro"])
        require(index[t["decision"]]["weekly"] == t["symbol"], "control diverges from weekly pick")
        tx = c.Sale(hour(p, t["decision"]), t["symbol"], hour(p, t["entry"]), hour(p, t["exit"]),
                    t["reason"], *[D(t[k]) for k in ("units", "buy", "sell", "debit", "credit", "net", "settled")])
        ledger[p, fee].append(tx)
    summaries = {}
    for row in previous:
        key = row["period"], int(row["micro"])
        totals = dict(sales=int(row["sales"]), cash=D(row["cash"]), expenses=D(row["expenses"]),
                      passive=D(row["passive"]))
        require(totals["sales"] == len(ledger[key]) and totals["cash"] == ledger[key][-1].settled,
                "historical ledger mismatch")
        summaries[key] = totals
    require(len(summaries) == len(ledger) == 12, "incomplete control set")
    return summaries, ledger, previous, sales


def new_scenario(period, name, index, direction, prices):
    start, end = r.PERIODS[period]
    reviews = []
    for h in range(start, end, 6):
        t = r.stamp(period, h)
        symbol = index[t][name]
        only = (r.Candidate(symbol, prices[symbol][h-1].close, True),) if symbol else ()
        reviews.append((h, direction[t], only))
    return reviews


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    index = frozen()
    rules, tapes = r.get_inputs()
    direction = same_history(index, tapes)
    existing, ledger, accounts, sales = controls(index)
    controls_n = len(sales)
    passes = {}
    for name in STRATEGIES[1:]:
        block = []
        for p, (start, end) in r.PERIODS.items():
            schedule = new_scenario(p, name, index, direction, tapes[p])
            for fee in r.FEES:
                prior = existing[p, fee]
                records, labels, reasons = r.chronological(schedule, end, name, D(fee) / 1000000, rules, tapes[p])
                row = r.summarize(p, name, fee, prior["passive"], records, labels, reasons, tapes[p])
                r.compare(row, records, prior, ledger[p, fee])
                require(len(records) == row["same_entry"] + row["new_entries"], "entry count mismatch")
                block.append(row)
                sales.extend(r.sale_row(p, name, fee, t) for t in records)
        passes[name] = all(not row["failed_checks"] for row in block if row["required"])
        for row in block:
            row["strategy_pass"] = int(passes[name])
            require(list(row) == list(accounts[0]), "account schema")
        accounts.extend(block)
    require(len(accounts) == 36 and sum(int(x["sales"]) for x in accounts) == len(sales), "missing output")
    c.export(HERE / "Accounts.csv", accounts)
    c.export(HERE / "Sales.csv", sales)
    receipt = dict(accounts=len(accounts), control_accounts_reused=12, control_sales_reused=controls_n,
                   new_accounts=24, new_sales=len(sales) - controls_n, sales=len(sales),
                   verified_weekly_slots=len(direction), passed=passes,
                   missing=sum(int(row["missing"]) for row in accounts),
                   unresolved=sum(int(row["unresolved"]) for row in accounts),
                   inputs={path.relative_to(BASE).as_posix(): pin for path, pin in LOCKS.items()},
                   preflight_sha256=APPROVED, settlement_sha256=digest(Path(__file__)),
                   outputs={name: {"sha256": digest(HERE / name), "bytes": (HERE / name).stat().st_size}
                            for name in ("Accounts.csv", "Sales.csv")})
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
