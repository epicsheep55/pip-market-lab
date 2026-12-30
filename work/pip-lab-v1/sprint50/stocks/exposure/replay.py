"""Independent post-close account reconstruction. CPython 3.12 -B -I -S."""
import csv
import hashlib
import io
import json
import sys
from decimal import Decimal as D, getcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[2] / "pulse33/operator/later"
FREEZE = HERE.parent / "freeze/Freeze.md"
PINS = {
    "calendar.csv": "4159eb626407dad051024f406848e2566296937fe370851da96648d80326db50",
    "prices.csv": "6fe74a735229614cea1f8fb682c265974814a9669c9176f0a03f6ccd4829c00f",
    "targets.json": "723104e2306f2c5c086e6f57d0a7118563edfcd634d46138ae3afddb5a63254e",
    "Monthly.json": "b67481c499ea3025a1f0c6e2d36a85af5dd0ef22300bf140b77105e87c027c81",
    "Freeze.md": "b356212a68771d99a7e9992d96cc17a529059a3d579cb1a2768c6d8be33dd7b5",
}
MONTHS = ("2026-08", "2026-09", "2026-10", "2026-11")
FUNDS = "SPY XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
ZERO = D(0)
START = D(40000)
EPS = D("1e-8")
getcontext().prec = 48


def require(test, why):
    if not test:
        raise ValueError(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_table(name):
    with (PRIOR / name).open(newline="", encoding="ascii") as f:
        return list(csv.DictReader(f))


def validate(keys, rows):
    require(len(keys) == 357 and keys == sorted(set(keys)), "calendar")
    require([r["Date"] for r in rows] == keys, "missing or duplicated row")
    for r in rows:
        for symbol in ("GOOGL", "NVDA", *FUNDS):
            require(r.get(symbol) and D(r[symbol]).is_finite() and D(r[symbol]) > 0,
                    "invalid price")


def source():
    for name, digest in PINS.items():
        require(sha(FREEZE if name == FREEZE.name else PRIOR / name) == digest, name)
    keys = [r["Date"] for r in read_table("calendar.csv") if r["Date"] <= "2026-11-30"]
    rows = read_table("prices.csv")
    validate(keys, rows)
    for invalid in [rows[:-1], rows + [rows[-1]], [*rows[:-1], dict(rows[-1], XLE="0")],
                    [*rows[:-1], dict(rows[-1], XLK="NaN")]]:
        try:
            validate(keys, invalid)
        except ValueError:
            continue
        raise AssertionError("accepted malformed input")
    panel = {r["Date"]: {s: D(r[s]) for s in FUNDS} for r in rows
             if r["Date"][:7] in MONTHS}
    require(len(panel) == 84, "test calendar")
    plan = json.loads((PRIOR / "targets.json").read_bytes(), parse_float=D)
    original = json.loads((PRIOR / "Monthly.json").read_bytes(), parse_float=D)["accounts"]
    return panel, plan, original


def replay(prices, targets, gap, bp):
    rate = D(bp) / 10000
    cash = start_month = peak = START
    peak_day = "initial cash"
    worst = ZERO
    loss = None
    holdings, days, monthly = {}, [], []
    for month in MONTHS:
        dates = [t for t in prices if t[:7] == month]
        weights = {} if gap and month == "2026-10" else targets[month]
        first_buy = 0
        buy_date = None
        start_index = len(days)
        for i, date in enumerate(dates):
            p = prices[date]
            opening = {s: q * p[s] for s, q in holdings.items()}
            before = cash + sum(opening.values(), ZERO)
            sales, buys = {}, {}
            exit_all = date == "2026-11-30" or (gap and date == "2026-09-30")
            if i == 0 or exit_all:
                for s, gross in opening.items():
                    intended = ZERO if exit_all else weights.get(s, ZERO) * before
                    excess = gross - intended
                    if intended == 0 or excess >= 25:
                        sales[s] = excess
                        if intended:
                            holdings[s] = intended / p[s]
                        else:
                            del holdings[s]
                cash += sum(sales.values(), ZERO) * (1 - rate) - len(sales)
                if i == 0 and sales:
                    first_buy = 3
            if i == first_buy and weights:
                nav = cash + sum((q * p[s] for s, q in holdings.items()), ZERO)
                requests = {s: w * nav - holdings.get(s, ZERO) * p[s]
                            for s, w in weights.items()}
                requests = {s: x for s, x in requests.items() if x >= 25}
                if requests:
                    require(cash > len(requests), "unfunded")
                    max_buy = (cash - len(requests)) / (1 + rate)
                    scale = min(D(1), max_buy / sum(requests.values()))
                    buys = {s: cost * scale for s, cost in requests.items()}
                    for s, cost in buys.items():
                        holdings[s] = holdings.get(s, ZERO) + cost / p[s]
                    cash -= sum(buys.values()) * (1 + rate) + len(buys)
                    buy_date = date
            if abs(cash) < D("1e-35"):
                cash = ZERO
            require(cash >= 0 and all(q > 0 for q in holdings.values()), "leverage")
            positions = {s: q * p[s] for s, q in holdings.items()}
            stock = sum(positions.values(), ZERO)
            turnover = sum(sales.values(), ZERO) + sum(buys.values(), ZERO)
            fees = rate * turnover + len(sales) + len(buys)
            require(abs(stock + cash - before + fees) < EPS, "account identity")
            reserve = stock * rate + len(holdings)
            mark = stock + cash - reserve
            if mark > peak:
                peak = mark
                peak_day = date
            drawdown = (peak - mark) / peak
            if drawdown > worst:
                worst = drawdown
                loss = dict(peak_day=peak_day, peak=peak, low_day=date, low=mark,
                            loss_usd=peak - mark, loss_pct=worst * 100)
            days.append(dict(date=date, carried_into_close=int(bool(opening)),
                             held_after_close=int(bool(holdings)), buys=len(buys),
                             sales=len(sales), fees=fees, turnover=turnover, cash=cash,
                             invested=stock, invested_pct=100 * stock / (stock + cash),
                             reserve=reserve, liquidation=mark, running_peak=peak,
                             drawdown_pct=100 * drawdown,
                             **{s: positions.get(s, ZERO) for s in FUNDS}))
            if gap and month == "2026-10":
                require(not opening and not holdings and mark == start_month == cash
                        and not turnover and not fees, "October exposure")
            if exit_all:
                require(not holdings and mark == cash, "unclosed units")
        current = days[start_index:]
        sums = {key: sum(d[key] for d in current) for key in ("buys", "sales", "fees", "turnover")}
        monthly.append(dict(month=month, purchase_session=buy_date, closing=mark,
                            net=mark - start_month, drawdown=worst, **sums))
        start_month = mark
    require(abs(sum(m["net"] for m in monthly) - cash + START) < EPS, "continuity")
    if gap:
        require(monthly[-1]["purchase_session"] == "2026-11-02", "re-entry")
    if loss:
        loss["recovery_day"] = next((d["date"] for d in days if d["date"] > loss["low_day"]
                                     and d["liquidation"] >= loss["peak"]), None)
    return days, dict(final=cash, net=cash - START,
                      carried_sessions=sum(d["carried_into_close"] for d in days),
                      invested_closes=sum(d["held_after_close"] for d in days),
                      mean_invested_pct=sum(d["invested_pct"] for d in days) / len(days),
                      fees=sum(m["fees"] for m in monthly), worst_decline=loss, months=monthly)


def serial(value):
    return f"{value:.12f}" if isinstance(value, D) else value


def build():
    panel, targets, original = source()
    details, summaries, errors = [], {}, []
    for rule in ("defensive", "equal", "spy", "cash"):
        for bp in (5, 20):
            for gap in ([False, True] if rule != "cash" else [False]):
                name = f"{rule}_{'gap' if gap else 'full'}_{bp}"
                series, result = replay(panel, targets[rule], gap, bp)
                if not gap:
                    old = original[rule][str(bp)]
                    for cur, prev in zip(result["months"], old["months"], strict=True):
                        for key, value in cur.items():
                            if isinstance(value, D):
                                errors.append(abs(value - prev[key]))
                            else:
                                require(value == prev[key], f"{name} {key}")
                    errors.append(abs(result["final"] - old["final"]))
                else:
                    control = summaries[f"{rule}_full_{bp}"]
                    require(all(abs(control["months"][i]["closing"] - result["months"][i]["closing"])
                                < EPS for i in (0, 1)), "September liquidation charged twice")
                    result["arithmetic_net_ex_oct"] = control["net"] - control["months"][2]["net"]
                    result["difference_from_subtraction"] = result["net"] - result["arithmetic_net_ex_oct"]
                summaries[name] = result
                details.extend(dict(path=name, **row) for row in series)
    require(max(errors) < EPS, "uninterrupted account mismatch")
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(details[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: serial(v) for k, v in row.items()} for row in details)
    csv_data = stream.getvalue().encode("ascii")
    report = dict(prior_hashes=PINS, program_sha256=sha(Path(__file__)),
                  scope_sha256=sha(HERE / "Scope.md"), rows=len(details),
                  daily_sha256=hashlib.sha256(csv_data).hexdigest(), continuous_comparisons=len(errors),
                  largest_absolute_difference=str(max(errors)), input_rejections=4,
                  sessions=len(panel), results=summaries)
    return {"Daily.csv": csv_data, "Results.json": (json.dumps(report, default=serial, indent=2)
                                                     + "\n").encode("ascii")}


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and sys.flags.isolated
            and sys.flags.no_site, "Use Python 3.12 -B -I -S")
    require(sys.argv[1:] in (["save"], ["check"]), "Specify save or check")
    for filename, content in build().items():
        path = HERE / filename
        if sys.argv[1] == "save":
            with path.open("xb") as f:
                f.write(content)
        require(path.read_bytes() == content, filename)
        print(filename, sha(path))
