"""PIP-182. Offline replay. The monetary unit is one millionth of a dollar."""
from collections import Counter, namedtuple
import csv
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent.parent / "three_places"
PLAN = "7c3831741b5e8d58118f4bc4a5eea9b7eef4b17f8f3da381580f396c70abc1ab"
PRICES = "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"
PARENT = "7b64909797b068d96a8b087e81ab186f299bc7e11333ce3da026eac7ee7f6b04"
NAMES = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
REFERENCE = ("BTC", "ETH", "BNB")
MODES = ("Absolute", "Relative", "Keep", "Hold", "Cash")
CASES = {"standard": (20, 3100), "stress": (50, 6200)}
WINDOWS = {"early": (date(2020, 1, 1), date(2023, 12, 31)),
           "later": (date(2024, 1, 1), date(2026, 11, 30))}
DAY = timedelta(days=1)
START = 8_000_000
TICKET = 620_000
Bar = namedtuple("Bar", "o h l c")


def require(value, problem="Reconciliation failed"):
    if not value:
        raise ValueError(problem)


def digest(blob):
    return sha256(blob).hexdigest()


def checked_file(path, expected):
    require(path == path.resolve() and path.is_file(), "Missing file " + path.name)
    data = path.read_bytes()
    require(digest(data) == expected, "Changed " + path.name)
    return data


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def save(name, body):
    dst = ROOT / name
    require(dst.resolve() == dst and dst.parent == ROOT)
    if not dst.exists():
        with dst.open("xb") as f:
            f.write(body)
    require(dst.read_bytes() == body, "Changed output, preserving original " + name)
    return digest(body)


def table(rows):
    data = io.StringIO(newline="")
    out = csv.DictWriter(data, list(rows[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return data.getvalue().encode()


def dates(first, last):
    return [first + i*DAY for i in range((last-first).days+1)]


def ticks(value):
    x = 100_000_000 * Decimal(value)
    require(x.is_finite() and x > 0 and x == int(x), "Bad price")
    return int(x)


def load_prices():
    doc = json.loads(checked_file(SOURCE / "Source.json", PRICES))
    known = {}
    for name, expected in doc["sources"].items():
        path = SOURCE / name
        require(path.resolve().is_relative_to(SOURCE))
        known[name] = checked_file(path, expected)
    symbols = json.loads(known["Reference.json"])["market"]
    minimum = {item["symbol"]: item["notional"][0]["minNotional"] for item in symbols}
    require(minimum == doc["minimum"] and all(Decimal(m) > Decimal("0.62") for m in minimum.values()))
    axis = dates(date(2019, 11, 1), date(2026, 11, 30))
    prices = {}
    for name in NAMES:
        bars = csv.reader(known["prices/" + name + ".csv"].decode().splitlines())
        support = csv.reader(known["support/" + name + ".csv"].decode().splitlines())
        require(next(bars) == ["date", "open", "high", "low", "close"])
        require(next(support) == ["open_ms", "volume", "close_ms", "trades"])
        quotes = {}
        for d, bar, aux in zip(axis, bars, support, strict=True):
            require(bar[0] == str(d) and d not in quotes)
            b = Bar(*(ticks(v) for v in bar[1:]))
            require(0 < b.l <= min(b.o, b.c) <= max(b.o, b.c) <= b.h)
            t = (d - date(1970, 1, 1)).days * 86400000
            require(int(aux[0]) == t and int(aux[2]) == t+86399999)
            volume = Decimal(aux[1])
            require(volume.is_finite() and volume > 0 and int(aux[3]) > 0)
            quotes[d] = b
        prices[name] = quotes
    require(sum(map(len, prices.values())) == doc["price_rows"] == 31044)
    return prices


def eligible(day, end):
    return day.weekday() == 0 and (end-day).days >= 6


def plan_decision(prices, day, mode):
    """Read exactly two closed Saturdays. No order, stop or current-day input here."""
    require(mode in MODES[:3] and day.weekday() == 0)
    returns = {t: Fraction(prices[t][day-2*DAY].c, prices[t][day-30*DAY].c)-1 for t in NAMES}
    mean = sum(returns[t] for t in REFERENCE) / 3
    order = sorted(NAMES, key=lambda t: (-returns[t], t))
    ranks = {t: i+1 for i, t in enumerate(order)}
    rising = [t for t in order if returns[t] > 0]
    keep = [t for t in rising if (mode != "Keep" or ranks[t] <= 5)
            and (mode != "Relative" or returns[t] > mean)]
    entrants = [t for t in rising[:3] if t in keep and len(rising) >= 6]
    return dict(returns=returns, mean=mean, order=order, ranks=ranks,
                rising=rising, keep=keep, entrants=entrants)


def can_buy(settled, cash, fee):
    return TICKET+2*fee <= min(820_000, cash, settled//10)


def proceeds(entry, exit_price, bps):
    amount = Fraction(TICKET, entry) * exit_price
    return int(amount), int(amount * Fraction(10_000-bps, 10_000)**2)


def names(items):
    return " ".join(sorted(items))


def simulate(prices, window, cost, mode):
    require(mode in MODES)
    first, last = WINDOWS[window]
    bps, flat = CASES[cost]
    debit = TICKET + 2 * flat
    active = mode in MODES[:3]
    info = dict(window=window, cost=cost, mode=mode, excluded="")
    days = dates(first, last)
    initial = next(d for d in days if d.weekday() == 0)
    orders, closes, denied, reviews = [], [], [], []
    positions = {}
    cash = settled = peak = START
    peak_day = worst_from = worst_to = first
    peak_level = START
    worst_ratio = Fraction(0)
    worst_cash = held_days = lot_days = high_count = 0

    def sell(ticker, value, reason):
        nonlocal cash, settled
        lot = positions.pop(ticker)
        gross, credit = proceeds(lot["price"], value, bps)
        net = credit - debit
        cash += credit
        settled += net
        sold.add(ticker)
        orders.append(dict(**info, ticker=ticker, entry=str(lot["opened"]), exit=str(day),
                           reason=reason, stake=TICKET, gross=gross-TICKET, net=net, cash=cash,
                           costs=gross-TICKET-net, fixed=2*flat, credit=credit, realized=settled,
                           sequence=len(orders)+1, elapsed=(day-lot["opened"]).days,
                           entry_ticks=lot["price"], exit_ticks_num=value.numerator,
                           exit_ticks_den=value.denominator, reviews_below5=lot["beyond"],
                           first_below5=lot["first"]))

    def buy(ticker):
        nonlocal cash
        require(ticker not in positions and ticker not in sold and len(positions) < 3)
        if not can_buy(settled, cash, flat):
            denied.append(dict(**info, date=str(day), ticker=ticker, free=cash,
                               settled=settled, required=debit, limit=settled//10))
            return False
        cash -= debit
        positions[ticker] = {"opened": day, "price": prices[ticker][day].o, "first": "", "beyond": 0}
        return True

    for day in days:
        sold = set()
        if active:
            old = names(positions)
            for t in sorted(positions):
                opening = prices[t][day].o
                if 100*opening <= 85*positions[t]["price"]:
                    sell(t, opening, "gap")
            if eligible(day, last):
                plan = plan_decision(prices, day, mode)
                gaps = names(sold)
                disposed = []
                beyond = []
                for t in sorted(positions):
                    if t not in plan["keep"]:
                        reason = ("rank" if mode == "Keep" else "nonpositive"
                                  if plan["returns"][t] <= 0 else "benchmark")
                        sell(t, prices[t][day].o, reason)
                        disposed.append(t)
                    elif plan["ranks"][t] > 5:
                        beyond.append(t)
                        positions[t]["beyond"] += 1
                        positions[t]["first"] = positions[t]["first"] or str(day)
                retained = names(positions)
                requests, opened, blocked, already, no_room, sold_today = [], [], [], [], [], []
                for t in plan["entrants"]:
                    if t in positions:
                        already.append(t)
                    elif t in sold:
                        sold_today.append(t)
                    elif len(positions) == 3:
                        no_room.append(t)
                    else:
                        requests.append(t)
                        (opened if buy(t) else blocked).append(t)
                reviews.append(dict(**info, date=str(day), known_close=str(day-2*DAY),
                    positive=len(plan["rising"]), top3=" ".join(plan["rising"][:3]), open_after=names(positions),
                    prior_close=str(day-30*DAY), mean=str(plan["mean"]), ranked=" ".join(plan["order"]),
                    eligible=" ".join(plan["entrants"]), before=old, opening_stops=gaps,
                    rule_sales=names(disposed), retained=retained, below_five=names(beyond),
                    already=" ".join(already), full=" ".join(no_room), sold_today=" ".join(sold_today),
                    requests=" ".join(requests), bought=" ".join(opened), denied=" ".join(blocked)))
        elif mode == "Hold" and day == initial:
            for t in REFERENCE:
                require(buy(t))
        high_count = max(high_count, len(positions))
        lot_days += len(positions)
        held_days += int(bool(positions))
        if active:
            for t in sorted(positions):
                barrier = Fraction(85*positions[t]["price"], 100)
                if prices[t][day].l <= barrier:
                    sell(t, barrier, "stop")
        if day == last:
            for t in sorted(positions):
                sell(t, prices[t][day].c, "end")
        require(cash >= 0 and cash + len(positions)*debit == settled)
        equity = cash + sum(proceeds(lot["price"], prices[t][day].c, bps)[1]
                            for t, lot in positions.items())
        if equity >= peak:
            peak, peak_day = equity, day
        draw = peak - equity
        worst_cash = max(worst_cash, draw)
        if Fraction(draw, peak) > worst_ratio:
            worst_ratio = Fraction(draw, peak)
            worst_from, worst_to, peak_level = peak_day, day, peak
        closes.append(dict(**info, date=str(day), positions=len(positions), cash=cash,
                           settled=settled, equity=equity, high=peak, draw=draw, tickers=names(positions)))

    require(not positions and cash == settled == START + sum(r["net"] for r in orders))
    require(len(orders) == len({(r["entry"], r["ticker"]) for r in orders}))
    recovery = next((r["date"] for r in closes if r["date"] > str(worst_to)
                     and r["equity"] >= peak_level), None) if worst_ratio else None
    best = max(orders, key=lambda r: r["net"], default=None)
    yearly = {str(year): 0 for year in range(first.year, last.year+1)}
    assets = Counter()
    for item in orders:
        yearly[item["exit"][:4]] += item["net"]
        assets[item["ticker"]] += item["net"]
    most = max(sorted(assets), key=assets.get, default=None)
    net = cash-START
    reasons = Counter(o["reason"] for o in orders)
    received = sum(o["credit"] for o in orders)
    require(received - len(orders)*debit == net)
    summary = dict(**info, sales=len(orders), wins=sum(o["net"] > 0 for o in orders),
        gross=sum(o["gross"] for o in orders), final=cash, net=net,
        fees=sum(o["costs"] for o in orders), rejected=len(denied), missing=0,
        stops=reasons["gap"] + reasons["stop"], without_best=net-max(0, best["net"] if best else 0),
        without_year=net-max([0]+list(yearly.values())), best=best, per_year=yearly, per_asset=dict(assets),
        max_positions=high_count, held_days=held_days, lot_days=lot_days, peak=peak, worst_usd_micro=worst_cash,
        drawdown_pct=round(float(worst_ratio*100), 9), from_peak=str(worst_from), trough=str(worst_to),
        recovery=recovery, without_asset=net-max([0]+list(assets.values())), top_asset=most, reasons=dict(reasons),
        count_by_asset=dict(Counter(o["ticker"] for o in orders)), total_debits=len(orders)*debit,
        total_credits=received, weeks=len(reviews), breadth_weeks=sum(v["positive"]>=6 for v in reviews),
        ceiling_slots=len(reviews)*3, ceiling_names=sum(len(v["eligible"].split()) for v in reviews),
        decisions_below5=sum(bool(v["below_five"]) for v in reviews),
        retained_below5=sum(o["reviews_below5"] for o in orders),
        extended_lots=sum(o["reviews_below5"]>0 for o in orders),
        first_denial=denied[0]["date"] if denied else None, denial_dates=len({r["date"] for r in denied}),
        same_day_sales=sum(o["elapsed"]==0 for o in orders))
    require(summary["gross"] - summary["fees"] == net)
    if active:
        require(summary["retained_below5"] == sum(len(v["below_five"].split()) for v in reviews))
        require(len(orders)+len(denied) == sum(len(v["requests"].split()) for v in reviews))
        require(len(orders) + len(denied) <= summary["ceiling_names"] <= summary["ceiling_slots"])
    return summary, orders, closes, denied, reviews


def compare_controls(artifacts):
    parent = json.loads(checked_file(SOURCE / "Computed.json", PARENT))
    counts = {}
    for name, fingerprint in parent.items():
        body = checked_file(SOURCE / name, fingerprint)
        if name.endswith(".json"):
            original = json.loads(body)
            current = json.loads(artifacts[name])
        else:
            original = list(csv.DictReader(io.StringIO(body.decode())))
            current = list(csv.DictReader(io.StringIO(artifacts[name].decode())))
        controls = ("Keep", "Hold", "Cash")
        known = [v for v in original if v["mode"] in controls and not v["excluded"]]
        actual = [v for v in current if v["mode"] in controls and not v["excluded"]]
        require(len(known) == len(actual), "Control count " + name)
        for expected, observed in zip(known, actual, strict=True):
            for k, value in expected.items():
                if k == "best" and value is not None:
                    require(all(observed[k][key] == v for key, v in value.items()), "Best sale")
                else:
                    require(value == observed[k], f"Control mismatch in {name} at {k}")
        counts[name] = len(known)
    return counts


def pair(candidate, keep):
    def mapping(orders):
        out = {(o["ticker"], o["entry"]): o for o in orders}
        require(len(out) == len(orders))
        return out
    a, b = mapping(candidate), mapping(keep)
    paired = []
    for t, start in sorted(a.keys() | b.keys(), key=lambda item: item[::-1]):
        left, right = a.get((t, start)), b.get((t, start))
        if not left:
            group = "keep_only"
        elif not right:
            group = "candidate_only"
        elif left["exit"] < right["exit"]:
            group = "earlier"
        elif left["exit"] > right["exit"]:
            group = "later"
        else:
            group = "same_date"
        paired.append(dict(ticker=t, entry=start, group=group,
            candidate_exit=left["exit"] if left else "", keep_exit=right["exit"] if right else "",
            candidate_net=left["net"] if left else None, keep_net=right["net"] if right else None,
            delta=(left["net"] if left else 0) - (right["net"] if right else 0)))
    return paired


def costs_fixed(orders):
    rate, flat = CASES["stress"]
    net = 0
    for o in orders:
        v = Fraction(o["exit_ticks_num"], o["exit_ticks_den"])
        credit = proceeds(o["entry_ticks"], v, rate)[1]
        net += credit-TICKET-2*flat
    return net


def evaluate(runs):
    groups = ("later", "same_date", "earlier", "candidate_only", "keep_only")
    all_pairs = []
    comparisons = {}
    stress = {}
    for w in WINDOWS:
        for mode in MODES[:3]:
            base, baseline = runs[w, "standard", mode][:2]
            actual, higher = runs[w, "stress", mode][:2]
            repriced = costs_fixed(baseline)
            def identity(orders):
                return [(o["ticker"], o["entry"], o["exit"], o["reason"]) for o in orders]
            stress[w+"/"+mode] = dict(standard_net=base["net"], stress_fixed_history=repriced,
                rate_effect=repriced-base["net"], funding_path_effect=actual["net"]-repriced,
                stress_net=actual["net"], unchanged_sales=identity(baseline)==identity(higher))
        for cost in CASES:
            for mode in MODES[:2]:
                x, sales = runs[w, cost, mode][:2]
                pairs = pair(sales, runs[w, cost, "Keep"][1])
                all_pairs.extend(dict(window=w, cost=cost, mode=mode, **p) for p in pairs)
                deltas = {s: x["net"]-runs[w,cost,s][0]["net"] for s in ("Keep","Hold","Cash")}
                if mode == "Relative":
                    deltas["Absolute"] = x["net"]-runs[w,cost,"Absolute"][0]["net"]
                require(sum(p["delta"] for p in pairs) == deltas["Keep"])
                failed = [s for s, value in deltas.items() if value <= 0]
                failed.extend(k for k in ("without_best", "without_asset") if x[k] <= 0)
                if x["sales"] < 100:
                    failed.append("sales")
                if x["missing"]:
                    failed.append("missing")
                contrast = {}
                for g in groups:
                    vals = [r["delta"] for r in pairs if r["group"] == g]
                    contrast[g] = {"entries": len(vals), "delta": sum(vals),
                                   "better": sum(v > 0 for v in vals)}
                comparisons[w+"/"+cost+"/"+mode] = dict(differences=deltas, failed=failed,
                                                        paired_with_keep=contrast)
    passed = {mode: all(not v["failed"] for k, v in comparisons.items() if k.endswith("/"+mode))
              for mode in MODES[:2]}
    return all_pairs, {"tests": comparisons, "passes": passed, "stress": stress}


def execute():
    panel = load_prices()
    outcomes = {}
    output_rows = [[] for _ in range(5)]
    for w in WINDOWS:
        for case in CASES:
            for mode in MODES:
                record = simulate(panel, w, case, mode)
                outcomes[w, case, mode] = record
                output_rows[0].append(record[0])
                for rows, part in zip(output_rows[1:], record[1:], strict=True):
                    rows.extend(part)
    artifacts = {"Accounts.json": encoded(output_rows[0])}
    for key, rows in zip(("Sales.csv", "Daily.csv", "Declined.csv", "Decisions.csv"), output_rows[1:], strict=True):
        artifacts[key] = table(rows)
    controls = compare_controls(artifacts)
    pairs, analysis = evaluate(outcomes)
    artifacts["Paired.csv"] = table(pairs)
    analysis["original_control_matches"] = controls
    later = {date.fromisoformat(r[k]) for r in output_rows[4] if r["window"] == "later"
             for k in ("prior_close","known_close")}
    analysis["reused_earlier_prices"] = [str(d) for d in sorted(later) if d <= WINDOWS["early"][1]]
    artifacts["Comparisons.json"] = encoded(analysis)
    return artifacts, output_rows[0]


def main():
    require(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, "Python 3.12 -B -I -S required")
    require(sys.argv[1:] in (["lock"], ["run"]), "Select lock or run")
    checked_file(ROOT / "Plan.md", PLAN)
    checked_file(SOURCE / "Source.json", PRICES)
    checked_file(SOURCE / "Computed.json", PARENT)
    lock = encoded({"plan": PLAN, "source": PRICES, "controls": PARENT,
                    "method": digest(Path(__file__).read_bytes())})
    if sys.argv[1] == "lock":
        print(save("Freeze.json", lock))
        return
    checked_file(ROOT/"Freeze.json", digest(lock))
    files, accounts = execute()
    saved = {k: save(k, v) for k, v in files.items()}
    print(save("Computed.json", encoded(dict(freeze=digest(lock), files=saved))))
    for a in accounts:
        print(*(a[k] for k in ("window","cost","mode","sales","final","without_best",
                                "without_asset","fees","rejected","drawdown_pct")))


if __name__ == "__main__":
    main()
