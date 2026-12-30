"""Read only the frozen rules and historical files. Use Python 3.12 -B -I -S."""
import csv
import json
import sys
from datetime import date
from decimal import Decimal as D, getcontext
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[2] / "pulse33" / "operator" / "later"
PIN = {
    HERE.parent / "freeze" / "Freeze.md": "b356212a68771d99a7e9992d96cc17a529059a3d579cb1a2768c6d8be33dd7b5",
    OLD / "prices.csv": "6fe74a735229614cea1f8fb682c265974814a9669c9176f0a03f6ccd4829c00f",
    OLD / "calendar.csv": "4159eb626407dad051024f406848e2566296937fe370851da96648d80326db50",
    OLD / "targets.json": "723104e2306f2c5c086e6f57d0a7118563edfcd634d46138ae3afddb5a63254e",
    OLD.parents[1] / "ideas" / "simulate.py": "098b09f5b966e5e106d55b53c7aab8926e23191c1cd3d22431cc970d899aa5e1",
}
SECTORS = "XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
MONTHS = ["2026-08", "2026-09", "2026-10", "2026-11"]
INITIAL = D(40000)
EPS = D("1e-35")
getcontext().prec = 55


def require(ok, issue):
    if not ok:
        raise ValueError(issue)


def close(x, y):
    require(abs(x - y) < EPS, (x, y))


def rows(file):
    with (OLD / file).open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def parse(raw, sessions):
    require([r["Date"] for r in raw] == sessions, "missing, duplicate or unordered session")
    panel = {}
    for row in raw:
        quote = {s: D(row[s]) for s in ["GOOGL", "NVDA", "SPY"] + SECTORS}
        require(all(p.is_finite() and p > 0 for p in quote.values()), "invalid close")
        panel[row["Date"]] = quote
    return panel


def signals(panel):
    targets = json.loads((OLD / "targets.json").read_text(encoding="ascii"), parse_float=D)
    result = {}
    for month in MONTHS:
        prior = [t for t in panel if t[:7] < month][-253:]
        require(len(prior) == 253, "short history")
        changes = {}
        for ticker in SECTORS:
            q = [Fraction(panel[t][ticker]) for t in prior]
            changes[ticker] = [round(10**12 * (b-a) / a) for a, b in zip(q, q[1:])]
        def score(basket):
            return min(map(sum, zip(*(changes[s] for s in basket))))
        chosen = max(combinations(SECTORS, 4), key=score)
        require(dict.fromkeys(chosen, D(".25")) == targets["defensive"][month], "signal")
        result[month] = dict(start=prior[0], through=prior[-1], basket=chosen)
    require(result[MONTHS[-1]]["through"] == "2026-10-30", "October data lost")
    return result


def ledger(panel, months, signals, mode, gap, bp):
    # Carry mark-to-market dollar holdings by ticker rather than a share ledger.
    rate = D(bp) / 10000
    cash = last = peak = INITIAL
    worst = D(0)
    holdings = {}
    previous = None
    trades, reports = [], []
    for m, days in months.items():
        basket = signals[m]["basket"] if mode == "defensive" else ("SPY",) if mode == "spy" else ()
        if gap and m == "2026-10":
            basket = ()
        opening_reserve = cash + sum(holdings.values()) - last
        begin = len(trades)
        purchase_day = 0
        pnl = D(0)
        for i, stamp in enumerate(days):
            for s, amount in holdings.items():
                holdings[s] = amount * panel[stamp][s] / panel[previous][s]
                pnl += holdings[s] - amount
            previous = stamp
            def post(symbol, change):
                nonlocal cash
                fee = 1 + abs(change) * rate
                cash -= change + fee
                holdings[symbol] = holdings.get(symbol, 0) + change
                require(holdings[symbol] >= 0 and cash > -EPS, "unfunded")
                if not holdings[symbol]:
                    del holdings[symbol]
                trades.append(dict(day=stamp, ticker=symbol, signed_buy=change, fee=fee,
                                   closed=symbol not in holdings, cash_after=cash))
            if i == 0:
                capital = cash + sum(holdings.values())
                for s in sorted(holdings):
                    excess = holdings[s] - (capital / len(basket) if s in basket else 0)
                    if excess >= 25 or s not in basket:
                        post(s, -excess)
                        purchase_day = 3
            if i == purchase_day and basket:
                slot = (cash + sum(holdings.values())) / len(basket)
                need = {s: slot - holdings.get(s, 0) for s in basket if slot - holdings.get(s, 0) >= 25}
                if need and cash > len(need):
                    pool = min(sum(need.values()), (cash - len(need)) / (1 + rate))
                    for s, amount in need.items():
                        post(s, amount * pool / sum(need.values()))
            reserve = len(holdings) + rate * sum(holdings.values())
            marked = cash + sum(holdings.values()) - reserve
            if stamp == "2026-11-30" or (gap and stamp == "2026-09-30"):
                for s in sorted(holdings):
                    post(s, -holdings[s])
                close(cash, marked)
                reserve = D(0)
            if gap and m == "2026-10":
                require(not holdings and len(trades) == begin, "October exposure")
                close(cash, last)
            peak = max(peak, marked)
            worst = max(worst, 1 - marked / peak)
        filled = trades[begin:]
        fees = sum((t["fee"] for t in filled), D(0))
        close(marked - last, pnl + opening_reserve - reserve - fees)
        reports.append(dict(month=m, sessions=len(days), close=marked, net=marked - last,
                            movement=pnl, charges=fees, opening_reserve=opening_reserve,
                            closing_reserve=reserve, trades=len(filled)))
        last = marked
    require(not holdings, "residual units")
    close(sum(r["net"] for r in reports), cash - INITIAL)
    if gap and mode != "cash":
        # Independent analytic check of the November buy-and-hold interval.
        entry = reports[1]["close"]
        n = len(basket)
        ending = sum(panel["2026-11-30"][s] / panel["2026-11-02"][s] for s in basket)
        close(cash, (entry - n) / (1 + rate) / n * ending * (1 - rate) - n)
    return dict(final=cash, net=cash-INITIAL, average=(cash-INITIAL)/4, drawdown=worst,
                fees=sum(t["fee"] for t in trades), purchases=sum(t["signed_buy"]>0 for t in trades),
                sales=sum(t["signed_buy"]<0 for t in trades), closures=sum(t["closed"] for t in trades),
                months=reports, ledger=trades)


def main():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and
            sys.flags.no_site and sys.flags.isolated, "Python 3.12 -B -I -S")
    for path, code in PIN.items():
        require(sha256(path.read_bytes()).hexdigest() == code, path.name)
    days = [x["Date"] for x in rows("calendar.csv") if x["Date"] < "2026-12"]
    require(days == sorted(set(days)) and len(days)==357 and
            all(date.fromisoformat(d).weekday()<5 for d in days), "calendar")
    months = {m:[d for d in days if d[:7] == m] for m in MONTHS}
    require(sum(map(len, months.values())) == 84, "test sessions")
    raw = rows("prices.csv")
    panel = parse(raw, days)
    k = days.index("2026-11-30")
    for invalid in (raw[:k], raw + [raw[k]], raw[:k]+[dict(raw[k], XLV="NaN")],
                    raw[:k]+[dict(raw[k], XLF="0")]):
        try:
            parse(invalid, days)
        except ValueError:
            continue
        raise ValueError("bad panel accepted")
    choices = signals(panel)
    report = dict(inputs={f.name:h for f,h in PIN.items()}, code=sha256(Path(__file__).read_bytes()).hexdigest(),
                  dates=len(days), required_prices=len(days)*12, missing=0, rejection_tests=4, decisions=choices)
    for rate in (5,20):
        group = report[str(rate)] = {}
        for name in ("defensive", "spy", "cash"):
            group[name] = ledger(panel, months, choices, name, False, rate)
            if name != "cash":
                group[name+"_gap"] = ledger(panel, months, choices, name, True, rate)
        old = group["defensive"]
        gap = group["defensive_gap"]
        close(old["months"][1]["close"], gap["months"][1]["close"])
        original = old["months"][-1]
        actual = gap["months"][-1]
        subtraction = old["net"] - old["months"][2]["net"]
        movement = actual["movement"] - original["movement"]
        fees = original["charges"] - actual["charges"]
        reserve = -original["opening_reserve"]
        close(gap["net"] - subtraction, movement + fees + reserve)
        group["difference"] = dict(original_ex_october=subtraction, gap_less_subtraction=gap["net"]-subtraction,
            november_movement_difference=movement, november_cost_effect=fees, reserve_effect=reserve,
            total_extra_paid=gap["fees"]-old["fees"], gap_less_spy_gap=gap["net"]-group["spy_gap"]["net"])
        for name, account in group.items():
            if name != "difference":
                print(rate,name,*(f"{account[x]:.6f}" for x in ("final","net","fees","drawdown")),
                      *(f"{r['net']:.6f}" for r in account["months"]))
        print({k:f"{v:.6f}" for k,v in group["difference"].items()})
    payload = (json.dumps(report, indent=2, default=lambda v: format(v, ".12f"))+"\n").encode("ascii")
    file = HERE / "Ledger.json"
    if sys.argv[1:] == ["save"]:
        with file.open("xb") as f:
            f.write(payload)
    else:
        require(sys.argv[1:] == ["check"], "save or check")
    require(file.read_bytes() == payload, "receipt mismatch")
    print("Verified", sha256(payload).hexdigest())


if __name__ == "__main__":
    main()
