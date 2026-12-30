"""Independent closed-horizon cash and daily-mark reconstruction. Python 3.12 -B -I -S."""
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_EVEN, localcontext
from hashlib import sha256
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ARCHIVE = LAB / "three_places"
PINS = {
    "sprint50/operator/cohort/Plan.md": "68956205ff2c58bdd6d1f6983b4306427b5d937677644daa748f5f40f0bf29bd",
    "pulse33/robustness/Plan.md": "4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023",
    "three_places/Source.json": "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8",
}
INITIAL = D(40000)
RATES = {"Base": D("0.002"), "Stress": D("0.005")}
ASSETS = ("BNB", "BTC", "ETH")
TICKERS = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()
ORIGIN = date(2019, 11, 1)
DAYS = [ORIGIN + timedelta(days=i) for i in range(2587)]


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def month_edge(i):
    return (date(2020+i//12, i%12+1, 1)-ORIGIN).days


def stamp(i):
    return DAYS[month_edge(i)].isoformat()[:7]


def verified(file, digest):
    data = file.read_bytes()
    require(sha256(data).hexdigest() == digest, file.name + " changed")
    return data


def load():
    inputs = {name: verified(LAB/name, digest) for name, digest in PINS.items()}
    manifest = json.loads(inputs["three_places/Source.json"])
    require(manifest["calendar_days"] == 2587 and manifest["price_rows"] == 31044, "manifest")
    require(month_edge(83) == len(DAYS) and DAYS[-1] == date(2026, 11, 30), "final day")

    def get(path):
        return verified(ARCHIVE/path, manifest["sources"][path])

    def data(path, header):
        rows = csv.reader(io.StringIO(get(path).decode("ascii")), strict=True)
        require(next(rows) == header.split(), "header")
        return rows

    limits = {}
    for row in json.loads(get("Reference.json"))["market"]:
        symbol = row["symbol"]
        name = symbol[:-4]
        size, = row["size"]
        money, = row["notional"]
        require(symbol.endswith("USDT") and name not in limits and row["asof"][:10]=="2026-12-28", "reference")
        require(size["filterType"] == "LOT_SIZE" and money["filterType"] == "NOTIONAL", "filters")
        step, low, high = (D(size[k]) for k in ("stepSize", "minQty", "maxQty"))
        minimum = D(money["minNotional"])
        require(0 < step <= low <= high and minimum == D(manifest["minimum"][symbol]) > 0, "limits")
        limits[name] = (step, low, high, minimum)
    require(sorted(limits) == TICKERS, "universe")
    bars = {}
    for name in TICKERS:
        p = data(f"prices/{name}.csv", "date open high low close")
        v = data(f"support/{name}.csv", "open_ms volume close_ms trades")
        bars[name] = []
        for expected, prices, support in zip(DAYS, p, v, strict=True):
            day, opening, high, low, close = prices
            ms0, volume, ms1, count = support
            ts = (expected-date(1970, 1, 1)).days*86400000
            require(day == expected.isoformat() and ms0 == str(ts) and ms1 == str(ts+86399999), "clock")
            o, h, l, c, vol = map(D, (opening, high, low, close, volume))
            require(all(x.is_finite() and x > 0 for x in (o, h, l, c, vol)), "bad price or volume")
            require(l <= min(o, c) and h >= max(o, c) and count.isdecimal() and int(count)>0, "range or count")
            bars[name].append((o, c, vol))
    return bars, limits


def refusal(q, price, limit, volume):
    step, low, high, minimum = limit
    if q*price < minimum:
        return "notional"
    if q < low or q > high or q % step:
        return "quantity"
    if 100*q > volume:
        return "volume"
    return None


def simulate(bars, limits, method, start, n, rate, omit=None):
    # Fixed is n successive settled batches. Hold is a single batch over the full horizon.
    step_months = 1 if method == "Fixed" else n
    cash = prior = peak = INITIAL
    fees = dd = D(0)
    sales = refused = 0
    changes = []
    attribution = defaultdict(D)
    for batch in range(start, start+n, step_months):
        buy_day, sale_day = month_edge(batch)+1, month_edge(batch+step_months)-1
        limit_dollars = (cash*10 // 1) / 100
        holdings = {}
        for coin in ASSETS:
            if coin == omit:
                continue
            rule = limits[coin]
            tape = bars[coin]
            px = tape[buy_day][0]
            one_lot = px*rule[0]*(1+rate)
            qty = (limit_dollars // one_lot)*rule[0]
            if refusal(qty, px, rule, tape[buy_day-1][2]):
                refused += 1
                continue
            gross = px*qty
            paid = gross*(1+rate)
            require(0 < paid <= limit_dollars < paid+one_lot and cash >= paid, "buy floor")
            cash -= paid
            fees += gross*rate
            holdings[coin] = (qty, paid)

        # First day's close is all cash, already tested on the prior sale or initial deposit.
        # Iterate to the pre-sale close. For Hold this includes intervening first days.
        for day in range(buy_day, sale_day):
            mark = cash + (1-rate)*sum(q*bars[c][day][1] for c, (q, _) in holdings.items())
            peak = max(peak, mark)
            dd = max(dd, (peak-mark)/peak)
            if DAYS[day+1].day == 1:
                changes.append(mark-prior)
                prior = mark
        for coin, (qty, paid) in holdings.items():
            px = bars[coin][sale_day][1]
            blocked = refusal(qty, px, limits[coin], bars[coin][sale_day-1][2])
            if blocked:
                return dict(status="withheld", reason=f"{coin} {DAYS[sale_day]} {blocked}",
                            sales=sales, refused=refused, passes=0)
            gross = qty*px
            received = gross*(1-rate)
            cash += received
            fees += gross*rate
            sales += 1
            attribution[coin] += received-paid
        changes.append(cash-prior)
        prior = cash
        peak = max(peak, cash)
        dd = max(dd, (peak-cash)/peak)
    require(len(changes) == n and cash-INITIAL == sum(changes) == sum(attribution.values()), "settlement")
    require(sales+refused == (3-int(omit is not None))*(n//step_months), "count")
    return dict(status="settled", end_usd=cash, fees_usd=fees, drawdown_pct=dd*100, sales=sales,
                refused=refused, passes=int(cash >= INITIAL + n*4000),
                every_month=int(min(changes) >= 4000), changes=changes, attribution=attribution)


def cases(bars, limits):
    rows = []
    for method in ("Fixed", "Hold"):
        for n in (12, 16):
            for i in range(84-n):
                for cost, fee in RATES.items():
                    row = dict(method=method, months=n, start=stamp(i), cost=cost, end=stamp(i+n-1))
                    result = simulate(bars, limits, method, i, n, fee)
                    changes = result.pop("changes", None)
                    ledger = result.pop("attribution", None)
                    row.update(result)
                    if result["passes"]:
                        omitted = min(ledger, key=lambda c: (-ledger[c], c))
                        revised = simulate(bars, limits, method, i, n, fee, omitted)
                        net = sum(changes) - max(max(changes), 0)
                        row.update(omitted=omitted, omit_end_usd=revised.get("end_usd"),
                                   omit_passes=revised["passes"], less_best_gain_usd=net,
                                   less_best_passes=int(net >= 4000*n))
                        if "reason" in revised:
                            row["reason"] = "omission only " + revised["reason"]
                    rows.append(row)
    require(len(rows) == len({(r["method"],r["months"],r["start"],r["cost"]) for r in rows}) == 560, "grid")
    return rows


def overview(rows):
    outputs = []
    for method in ("Fixed", "Hold"):
        for months in (12, 16):
            matching = [r for r in rows if r["method"]==method and r["months"]==months]
            by_date = defaultdict(dict)
            for row in matching:
                by_date[row["start"]][row["cost"]] = row
            require(all(set(pair)==set(RATES) for pair in by_date.values()), "unpaired")
            hits = {k:v for k, v in by_date.items() if all(x["passes"] for x in v.values())}
            separate = []
            for k in sorted(hits, key=lambda s: hits[s]["Base"]["end"]):
                if not separate or k > separate[-1][1]:
                    separate.append([k, hits[k]["Base"]["end"]])
            summary = dict(method=method, months=months, starts=len(by_date), joint=len(hits),
                           joint_starts=list(hits), later_n=sum(k >= "2022-01" for k in by_date),
                           later_joint=sum(k >= "2022-01" for k in hits), disjoint_bound=separate)
            for label in ("every_month", "omit_passes", "less_best_passes"):
                summary[label+"_both"] = sum(all(r.get(label) for r in pair.values()) for pair in by_date.values())
            for cost in RATES:
                group = [v[cost] for v in by_date.values()]
                done = [r for r in group if r["status"]=="settled"]
                wins = [r for r in done if r["passes"]]
                ends = [r["end_usd"] for r in done]
                out = dict(withheld=len(group)-len(done), conditional=len(group)!=len(done), passes=len(wins),
                           refusals=sum(r["refused"] for r in group), sales=sum(r["sales"] for r in group),
                           every_month=sum(r["every_month"] for r in done), above_cash=sum(x>INITIAL for x in ends),
                           later_passes=sum(r["start"] >= "2022-01" for r in wins),
                           omit_passes=sum(r["omit_passes"] for r in wins),
                           less_best_passes=sum(r["less_best_passes"] for r in wins),
                           removed=Counter(r["omitted"] for r in wins))
                if done:
                    out.update(minimum=min(ends), median=median(ends), maximum=max(ends),
                               worst_drawdown_pct=max(r["drawdown_pct"] for r in done))
                summary[cost] = out
            outputs.append(summary)
    return outputs


def render(value):
    return format(value, ".12f") if isinstance(value, D) else value


def build():
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.rounding = ROUND_HALF_EVEN
        bars, limits = load()
        rows = cases(bars, limits)
        summary = overview(rows)
        columns = ("method months start cost end status end_usd passes fees_usd drawdown_pct every_month sales "
                   "refused omitted omit_end_usd omit_passes less_best_gain_usd less_best_passes reason").split()
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: render(v) for k, v in row.items()})
        records = buffer.getvalue().encode("ascii")
        info = dict(protocol=PINS, plan_sha256=sha256((HERE/"Plan.md").read_bytes()).hexdigest(),
                    code_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), cases_sha256=sha256(records).hexdigest(),
                    cases=len(rows), idle_cash=40000, components=summary)
        print("Cases", info["cases_sha256"])
        for s in summary:
            print(s["method"], s["months"], s["Base"]["passes"], s["Stress"]["passes"],
                  s["joint"], s["later_joint"], s["omit_passes_both"], s["less_best_passes_both"],
                  s["every_month_both"], s["disjoint_bound"])
        return {"Cases.csv": records, "Summary.json": (json.dumps(info, default=render, indent=2)+"\n").encode("ascii")}


if __name__ == "__main__":
    require(sys.version_info[:2] == (3,12) and sys.argv[1:] in ([],["--save"]), "Python 3.12, --save or no option")
    for name, data in build().items():
        path = HERE / name
        if sys.argv[1:]:
            with path.open("xb") as output:
                output.write(data)
        else:
            require(path.read_bytes()==data, name+" differs on replay")
