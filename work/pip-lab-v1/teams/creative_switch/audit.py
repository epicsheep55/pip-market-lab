"""Explain the sealed PIP-169 failure. Preserve selections and timing."""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, localcontext
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SEALED = "049b5196cb6baadbbca7821e51b80cc112c6f348ca09796e69a4c946e6d07f09"
SCOPE = "82487f34563099a0f928f8e8cae23334dc2af46ce700bc0038c19c62bb053858"
DAY = timedelta(days=1)


def check(ok):
    if not ok:
        raise ValueError("Attribution reconciliation failed")


def hash_bytes(b):
    return hashlib.sha256(b).hexdigest()


def source(file, fingerprint):
    p = HERE / file
    check(p == p.resolve() and p.parent == HERE)
    b = p.read_bytes()
    check(hash_bytes(b) == fingerprint)
    return b


def reconcile(rows, summary, case):
    rate, fee = (Decimal("0.998"), 3100) if case == "standard" else (Decimal("0.995"), 6200)
    sales = []
    available = 8000000
    held = False
    previous_symbol = None
    for r in rows:
        status = r["reason"]
        check(held == (status == "halted"))
        if status in ("closed", "unpriced", "no_entry", "funding"):
            check((620000+2*fee <= min(820000, available//10)) == (status != "funding"))
        if status in ("closed", "unpriced"):
            check(r["symbol"] and previous_symbol != r["symbol"])
            available -= 620000 + fee
        if status == "closed":
            with localcontext() as ctx:
                ctx.prec = 64
                gross = 620000 * Decimal(r["exit"]) / Decimal(r["entry"])
                payout = int(gross * rate * rate) - fee
            check(int(gross) - 620000 == int(r["gross"]))
            check(payout - 620000 - fee == int(r["net"]))
            check(int(r["gross"]) - int(r["net"]) == int(r["charge"]))
            available += payout
            sales.append(r)
        elif status == "unpriced":
            held = True
            check(r["entry"] and r["gap"] and not r["exit"])
        if held:
            check(not r["net"] and not r["settled"])
        else:
            check(int(r["settled"]) == available)
        check(int(r["available"]) == available)
        previous_symbol = r["symbol"] if status == "closed" else None
    check(available == summary["available"] and len(sales) == summary["sales"])
    check(Counter(r["reason"] for r in rows) == summary["decisions"])
    check(summary["net"] == (None if held else available-8000000))
    check(summary["ending"] == (None if held else available))
    check(sum(int(r["net"]) for r in sales) == summary["booked"])
    return sales


def explain(sales, weeks):
    top = max(sales, key=lambda x: int(x["gross"]))
    gross = sum(int(r["gross"]) for r in sales)
    deductions = sum(int(r["charge"]) for r in sales)
    fixed = 6200 * len(sales)
    proportional = deductions - fixed
    chosen = {}
    training = set()
    for monday, v in weeks.items():
        styles = v["choices"]
        if styles["cautious"] is None:
            continue
        week = date.fromisoformat(monday)
        training.update((week-DAY*k).isoformat() for k in range(1, 15))
        dates = [x for x in sales if x["week"] == monday]
        chosen[monday] = dict(style=styles["cautious"], prior=styles["prior"],
                              sales=len(dates), net=sum(int(x["net"]) for x in dates))
    check(sum(k["sales"] for k in chosen.values()) == len(sales))
    return dict(gross=gross, fixed=fixed, proportional=proportional,
                after_proportional=gross-proportional, net=gross-deductions,
                best_gross_day=top["day"], best_gross_symbol=top["symbol"],
                best_gross=int(top["gross"]), gross_without_best=gross-max(0, int(top["gross"])),
                weeks=chosen, different=sum(x["style"] != x["prior"] for x in chosen.values()),
                input_dates=sorted(training))


def run():
    source("Attribution.md", SCOPE)
    result = json.loads(source("Results.json", SEALED))
    source("Plan.md", result["plan"])
    source("switch.py", result["method"])
    files = {k: source(k, h) for k, h in result["files"].items()}
    weeks = json.loads(files["Monday.json"])
    rows = list(csv.DictReader(io.StringIO(files["Decisions.csv"].decode("ascii"))))
    index = {}
    for r in rows:
        key = (r["group"]+"/"+r["phase"], r["cost"], r["policy"])
        index.setdefault(key, []).append(r)
    check(len(rows) == result["rows"] == 11680 and len(index) == 64)
    paths = {}
    gaps = {}
    for (window, case, rule), block in index.items():
        w = result["windows"][window]
        first = date.fromisoformat(w["left"])
        end = date.fromisoformat(w["right_exclusive"])
        check(len(block) == (end-first).days)
        for i, r in enumerate(block):
            d = first + i*DAY
            check(r["day"] == str(d) and r["week"] == str(d-d.weekday()*DAY))
            check(r["style"] == (weeks[window][r["week"]]["choices"][rule] or ""))
        summary = w[case]["accounts"][rule]
        sales = reconcile(block, summary, case)
        if summary["unresolved"]:
            gaps["/".join((window, case, rule))] = dict(summary["unresolved"],
                closed=len(sales), booked=summary["booked"], halted=summary["decisions"].get("halted", 0))
        if rule == "cautious" and case == "standard":
            paths[window] = explain(sales, weeks[window])
            check(paths[window]["net"] == summary["net"])
    shared = sorted(set(paths["majors/later"]["input_dates"]) & set(paths["solana/later"]["input_dates"]))
    return dict(scope=SCOPE, result=SEALED, audit=hash_bytes(Path(__file__).read_bytes()),
                verified_rows=len(rows), accounts=len(index), incomplete=gaps,
                shared_later_scoring_dates=shared, units="microdollars", cautious=paths)


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated
          and sys.dont_write_bytecode)
    output = run()
    body = (json.dumps(output, sort_keys=True, indent=2)+"\n").encode()
    path = HERE / "Attribution.json"
    check(path.resolve() == path)
    if not path.exists():
        with path.open("xb") as f:
            f.write(body)
    check(path.read_bytes() == body)
    print(hash_bytes(body), output["verified_rows"], len(output["incomplete"]))
    for key, value in output["cautious"].items():
        print(key, {k:v for k,v in value.items() if k != "input_dates"})
    print(output["shared_later_scoring_dates"])
