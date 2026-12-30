"""Reprice PIP-605 with a September liquidation and one calendar month in cash."""
import hashlib
import json
import math
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "pulse33" / "operator" / "later"
START = 40000
MONTHS = ("2026-08", "2026-09", "2026-10", "2026-11")
PINS = {
    "calendar.csv": "4159eb626407dad051024f406848e2566296937fe370851da96648d80326db50",
    "prices.csv": "6fe74a735229614cea1f8fb682c265974814a9669c9176f0a03f6ccd4829c00f",
    "monthly.py": "2a07c631f02726fba9e0eafceb57604ff9d109442f10731079a20819de03481a",
    "targets.json": "723104e2306f2c5c086e6f57d0a7118563edfcd634d46138ae3afddb5a63254e",
    "Monthly.json": "b67481c499ea3025a1f0c6e2d36a85af5dd0ef22300bf140b77105e87c027c81",
    "../../ideas/simulate.py": "098b09f5b966e5e106d55b53c7aab8926e23191c1cd3d22431cc970d899aa5e1",
}
FREEZE = "b356212a68771d99a7e9992d96cc17a529059a3d579cb1a2768c6d8be33dd7b5"


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def near(a, b):
    need(abs(a - b) <= 1e-8, (a, b))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs():
    need(digest(HERE / "freeze" / "Freeze.md") == FREEZE, "Changed freeze")
    for file, pin in PINS.items():
        need(digest(SOURCE / file) == pin, file)
    later = runpy.run_path(str(SOURCE / "monthly.py"))
    model = runpy.run_path(str(SOURCE / "../../ideas/simulate.py"))
    panel = later["load"]()
    months = {mo: [(d, {s: float(v) for s, v in p.items()})
                   for d, p in panel.items() if d[:7] == mo] for mo in MONTHS}
    expected = json.loads((SOURCE / "Monthly.json").read_bytes())
    targets = json.loads((SOURCE / "targets.json").read_bytes())
    rows = [dict(Date=d, **v) for d, v in panel.items()]
    october = list(panel).index("2026-10-30")
    for corrupt in (rows[:october] + rows[october+1:],
                    rows[:october] + rows[october-1:],
                    rows[:october] + [dict(rows[october], XLE="0")] + rows[october+1:]):
        try:
            later["valid"](corrupt, list(panel))
        except ValueError:
            continue
        raise ValueError("Damaged October price accepted")
    # Verify all four frozen choices with the original rolling signal. No outside price series.
    labels = list(panel)
    exact = [[model["Fraction"](panel[d][s]) for s in model["FUNDS"]] for d in labels]
    decisions = []
    for mo in MONTHS:
        end = labels.index(months[mo][0][0])
        window = exact[end - 253:end]
        changes = [model["returns"](a, b) for a, b in zip(window, window[1:])]
        need(len(changes) == 252 and labels[end-1][:7] < mo, "Bad chronology")
        best = max(model["BASKETS"], key=lambda g: min(sum(row[j] for j in g)
                                                       for row in changes))
        decision = dict(month=mo, signal_end=labels[end-1], signal_start=labels[end-253],
                        selected=[model["FUNDS"][j] for j in best])
        decisions.append(decision)
        need(targets["defensive"][mo] == dict.fromkeys(decision["selected"], .25),
             "Changed defensive signal")
    need(decisions[-1]["signal_end"] == "2026-10-30", "October signal missing")
    return model["Account"], months, targets, decisions, expected["accounts"]


def replay(account, months, weights, bp, gap):
    history = []
    for mo, days in months.items():
        w = {} if gap and mo == "2026-10" else weights[mo]
        final = mo == "2026-11" or (gap and mo == "2026-09")
        row = account.month(days, w, final)
        row.update(first=days[0][0], last=days[-1][0],
                   purchase_session=days[3 if row["delayed"] else 0][0] if row["buys"] else None)
        near(row["fees"], row["sales"] + row["buys"] + row["turnover"] * int(bp) / 10000)
        need(not row["unfunded"], "Unfunded tickets")
        if final or (gap and mo == "2026-10"):
            need(not account.units, "Residual holdings")
            near(account.cash, row["closing"])
        history.append(row)
    if gap:
        need(history[1]["last"] == "2026-09-30" and history[2]["inactive"] and
             history[2]["fees"] == history[2]["net"] == history[2]["turnover"] == 0 and
             history[3]["purchase_session"] == "2026-11-02" and
             history[3]["last"] == "2026-11-30", "October cash or November timing failed")
    net = account.cash - START
    near(net, math.fsum(r["net"] for r in history))
    fees = math.fsum(r["fees"] for r in history)
    return dict(months=history, final=account.cash, net=net, avg=net / 4,
                fees=fees, gross_before_fees=net + fees, drawdown=account.dd,
                buys=sum(r["buys"] for r in history), sales=sum(r["sales"] for r in history),
                closures=sum(r["closures"] for r in history),
                turnover=math.fsum(r["turnover"] for r in history),
                down_months=sum(r["net"] < 0 for r in history),
                at_goal=sum(r["net"] >= 4000 for r in history),
                shortfall_to_goal=56000 - account.cash)


def report():
    Account, months, targets, decisions, saved = inputs()
    paths, bridge = {}, {}
    for bp, level in (("5", "standard"), ("20", "stress")):
        book = paths[bp] = {}
        for rule in ("defensive", "equal", "spy", "cash"):
            for gap in ([False] if rule == "cash" else [False, True]):
                path = replay(Account(START, level), months, targets[rule], bp, gap)
                book[rule + ("_skip" if gap else "")] = path
                if not gap:
                    original = saved[rule][bp]
                    need(original["months"] == path["months"], "Control mismatch")
                    for k in ("fees", "drawdown", "final", "avg"):
                        near(path[k], original[k])
                else:
                    for i in (0, 1):
                        near(path["months"][i]["net"], book[rule]["months"][i]["net"])
        full, skip = book["defensive"], book["defensive_skip"]
        subtraction = full["net"] - full["months"][2]["net"]
        near(subtraction, saved["defensive"][bp]["without_best"])
        nov_delta = skip["months"][3]["net"] - full["months"][3]["net"]
        near(skip["net"] - subtraction, nov_delta)
        bridge[bp] = dict(subtraction_only_net=subtraction, repriced_minus_subtraction=nov_delta,
                          incremental_fees=skip["fees"] - full["fees"],
                          incremental_turnover=skip["turnover"] - full["turnover"],
                          gap_vs_continuous=skip["final"] - full["final"],
                          gap_vs_spy_gap=skip["final"] - book["spy_skip"]["final"],
                          gap_vs_equal_gap=skip["final"] - book["equal_skip"]["final"])
    return dict(start=START, sample="Existing August-November 2026 historical sessions",
                sessions={k: len(v) for k, v in months.items()}, decisions=decisions, paths=paths,
                bridge=bridge, missing_prices=0, damaged_inputs_rejected=3,
                new_sessions=0, broker_orders=0, eligible_sales=0, pins=PINS,
                freeze_sha256=FREEZE, code_sha256=digest(Path(__file__)))


if __name__ == "__main__":
    need(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and
         sys.flags.isolated and sys.flags.no_site, "Use Python 3.12 -B -I -S")
    need(sys.argv[1:] in (["save"], ["check"]), "Expected save or check")
    data = report()
    payload = (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    receipt = HERE / "Replay.json"
    if sys.argv[1] == "save":
        with receipt.open("xb") as f:
            f.write(payload)
    need(receipt.read_bytes() == payload, "Changed replay")
    print("Verified", digest(receipt))
    for bp, book in data["paths"].items():
        print(bp, data["bridge"][bp])
        for name, value in book.items():
            print(name, {k: round(v, 6) for k, v in value.items() if k != "months"})
            if name.startswith("defensive"):
                print([round(m["net"], 5) for m in value["months"]])
