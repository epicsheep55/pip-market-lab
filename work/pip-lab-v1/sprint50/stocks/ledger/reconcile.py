"""Offline 40-digit cash and turnover reconciliation. Run with Python 3.12 -B -I -S."""
import csv
from decimal import Decimal as D, getcontext
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[2] / "pulse33" / "operator" / "later"
PINS = {
    "calendar.csv": "4159eb626407dad051024f406848e2566296937fe370851da96648d80326db50",
    "prices.csv": "6fe74a735229614cea1f8fb682c265974814a9669c9176f0a03f6ccd4829c00f",
    "targets.json": "723104e2306f2c5c086e6f57d0a7118563edfcd634d46138ae3afddb5a63254e",
    "Monthly.json": "b67481c499ea3025a1f0c6e2d36a85af5dd0ef22300bf140b77105e87c027c81",
    "../../ideas/simulate.py": "098b09f5b966e5e106d55b53c7aab8926e23191c1cd3d22431cc970d899aa5e1",
    "../../../sprint50/stocks/freeze/Freeze.md": "b356212a68771d99a7e9992d96cc17a529059a3d579cb1a2768c6d8be33dd7b5",
}
MONTHS = ["2026-08", "2026-09", "2026-10", "2026-11"]
START = D(40000)
ZERO = D(0)
getcontext().prec = 40


def require(ok, message):
    if not ok:
        raise ValueError(message)


def close(a, b, tolerance=D("1e-26")):
    require(abs(a-b) <= tolerance, f"Mismatch {a} versus {b}")


def load():
    for name, digest in PINS.items():
        require(sha256((SRC / name).read_bytes()).hexdigest() == digest, name)
    with (SRC / "calendar.csv").open(encoding="ascii", newline="") as stream:
        dates = [r["Date"] for r in csv.DictReader(stream) if r["Date"] < "2026-12-01"]
    with (SRC / "prices.csv").open(encoding="ascii", newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(len(dates) == 357 and dates == sorted(set(dates)) == [r["Date"] for r in rows], "sessions")
    calendar = {m: [] for m in MONTHS}
    for row in rows:
        stamp = row.pop("Date")
        marks = {s: D(x) for s, x in row.items()}
        require(len(marks) == 12 and all(x.is_finite() and x > 0 for x in marks.values()), "price gap")
        if stamp[:7] in calendar:
            calendar[stamp[:7]].append((stamp, marks))
    require(sum(map(len, calendar.values())) == 84, "coverage")
    targets = json.loads((SRC / "targets.json").read_bytes(), parse_float=D)
    controls = json.loads((SRC / "Monthly.json").read_bytes(), parse_float=D)["accounts"]
    return calendar, targets, controls


def simulate(calendar, targets, bp, gap):
    rate = D(bp) / 10000
    cash = opening = peak = START
    dd = ZERO
    holdings, tickets, months = {}, [], []

    def book(s, side, principal):
        nonlocal cash
        fee = 1 + rate * principal
        require(principal > 0, "nonpositive ticket")
        flow = principal - fee if side == "sell" else -principal - fee
        cash += flow
        if abs(cash) < D("1e-26"):
            cash = ZERO
        require(cash >= 0, "overdraft")
        tickets.append(dict(date=date, symbol=s, side=side, price=prices[s], principal=principal,
                            fee=fee, cash_flow=flow, cash_after=cash))

    for month, sessions in calendar.items():
        weights = {} if gap and month == "2026-10" else targets[month]
        first_ticket = len(tickets)
        cash_start = cash
        closures = 0
        for day, (date, prices) in enumerate(sessions):
            values = {s: q*prices[s] for s, q in holdings.items()}
            equity = cash + sum(values.values(), ZERO)
            if day == 0:
                for s in sorted(values):
                    wanted = equity * weights.get(s, ZERO)
                    delta = values[s] - wanted
                    if not wanted or delta >= 25:
                        book(s, "sell", delta)
                        if wanted:
                            holdings[s] = wanted / prices[s]
                        else:
                            del holdings[s]
                            closures += 1
                purchase_day = 3 if len(tickets) > first_ticket else 0
            if day == purchase_day:
                demand = {s: equity * w - values.get(s, ZERO) for s, w in weights.items()}
                demand = {s: x for s, x in demand.items() if x >= 25}
                if demand and cash > len(demand):
                    factor = min(D(1), (cash - len(demand)) / (1 + rate) / sum(demand.values()))
                    for s in sorted(demand):
                        buy = factor * demand[s]
                        book(s, "buy", buy)
                        holdings[s] = holdings.get(s, ZERO) + buy / prices[s]
            value = sum((q * prices[s] for s, q in holdings.items()), ZERO)
            reserve = len(holdings) + value * rate
            mark = cash + value - reserve
            if date == "2026-11-30" or (gap and date == "2026-09-30"):
                for s in sorted(holdings):
                    book(s, "sell", prices[s] * holdings.pop(s))
                    closures += 1
                close(cash, mark)
                reserve = ZERO
            if gap and month == "2026-10":
                require(not holdings and cash == cash_start and len(tickets) == first_ticket, "October exposure")
            peak = max(peak, mark)
            dd = max(dd, 1 - mark/peak)
        trades = tickets[first_ticket:]
        buys = [t for t in trades if t["side"] == "buy"]
        sales = [t for t in trades if t["side"] == "sell"]
        buy = sum((t["principal"] for t in buys), ZERO)
        sold = sum((t["principal"] for t in sales), ZERO)
        fees = sum((t["fee"] for t in trades), ZERO)
        turnover = buy + sold
        close(fees, len(trades) + turnover*rate)
        close(cash, cash_start + sold - buy - fees)
        months.append(dict(month=month, cash_start=cash_start, cash_end=cash, interest=ZERO,
                           opening=opening, closing=mark, reserve=reserve, net=mark-opening,
                           buys=len(buys), sales=len(sales), closures=closures,
                           purchase_session=buys[0]["date"] if buys else None,
                           purchased=buy, sold=sold, fees=fees, turnover=turnover, drawdown=dd))
        opening = mark
    require(not holdings, "residual units")
    totals = {k: sum(m[k] for m in months) for k in ("buys","sales","closures","purchased","sold",
                                                    "fees","turnover","interest","net")}
    close(cash, START + totals["net"])
    close(cash, START + totals["sold"] - totals["purchased"] - totals["fees"] + totals["interest"])
    close(totals["fees"], len(tickets) + rate*totals["turnover"])
    return dict(start=START, final=cash, months=months, tickets=tickets, fixed_fees=len(tickets),
                variable_fees=totals["turnover"] * rate, **totals)


def reconcile():
    calendar, targets, controls = load()
    cases = {}
    matched = 0
    for bp in ("5", "20"):
        accounts = cases[bp] = {}
        for rule in ("defensive", "spy", "cash"):
            base = accounts[rule] = simulate(calendar, targets[rule], bp, False)
            original = controls[rule][bp]
            for a, b in zip(base["months"], original["months"], strict=True):
                for k in ("net", "closing", "fees", "turnover", "drawdown", "buys", "sales", "closures"):
                    close(a[k], b[k], D("1e-7"))
                    matched += 1
                require(a["purchase_session"] == b["purchase_session"], "purchase day mismatch")
            close(base["final"], original["final"], D("1e-7"))
            if rule == "cash":
                require(base["final"] == START and not base["tickets"], "cash benchmark")
                continue
            gap = accounts[rule + "_gap"] = simulate(calendar, targets[rule], bp, True)
            for i in (0,1):
                close(base["months"][i]["closing"], gap["months"][i]["closing"])
            require(gap["months"][3]["purchase_session"] == "2026-11-02", "November start")
            close(gap["months"][1]["cash_end"], gap["months"][3]["cash_start"])
            close(base["months"][1]["reserve"], gap["months"][1]["fees"] - base["months"][1]["fees"])
            splice = base["net"] - base["months"][2]["net"]
            gap["difference"] = dict(subtraction_gain=splice, versus_subtraction=gap["net"]-splice,
                                     versus_full=gap["final"]-base["final"],
                                     added_fees=gap["fees"]-base["fees"],
                                     added_turnover=gap["turnover"]-base["turnover"])
            close(gap["net"]-splice, gap["months"][3]["net"]-base["months"][3]["net"])
    return dict(inputs=PINS, code_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                matched_baseline_monthly_fields=matched, sessions=84, missing=0, scenarios=cases)


if __name__ == "__main__":
    require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and sys.flags.isolated
            and sys.flags.no_site and sys.argv[1:] in (["save"], ["check"]), "Python 3.12 -B -I -S and save/check required")
    result = reconcile()
    data = (json.dumps(result, indent=2, default=str, sort_keys=True) + "\n").encode()
    path = HERE / "Ledger.json"
    if sys.argv[1] == "save":
        with path.open("xb") as file:
            file.write(data)
    require(path.read_bytes() == data, "receipt changed")
    print(sha256(data).hexdigest(), result["matched_baseline_monthly_fields"], "fields matched")
    for bp, paths in result["scenarios"].items():
        for name, row in paths.items():
            print(bp, name, "final, fees, turnover, bought, sold, buys, sales, closures:",
                  *(round(row[k], 4) for k in ("final", "fees", "turnover", "purchased", "sold", "buys", "sales", "closures")))
            if name.startswith("defensive"):
                print("Monthly net, end cash, fee, turnover, reserve, buy day")
                for m in row["months"]:
                    print(m["month"], *(round(m[k], 4) for k in ("net","cash_end","fees","turnover","reserve")),m["purchase_session"])
                print({k: round(v,4) for k,v in row.get("difference",{}).items()})
