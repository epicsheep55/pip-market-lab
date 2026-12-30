"""Independent PIP-178 event-queue reconstruction. Standard library, offline."""
import csv
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from hashlib import sha256
from heapq import heappush, heappop
from io import StringIO
from itertools import combinations
import json
from pathlib import Path
from statistics import median
import sys

OUT = Path(__file__).resolve().parent
TEAM = OUT.parent
INPUT = TEAM.parent.parent / "three_places"
ASSETS = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
FIXED = ("BNB", "BTC", "ETH")
WINDOWS = {"early": (date(2020, 1, 1), date(2023, 12, 31)),
           "later": (date(2024, 1, 1), date(2026, 11, 30))}
FEES = {"standard": (20, 3100), "stress": (50, 6200)}
START, STAKE = 8_000_000, 620_000
ORIGIN = date(2019, 11, 1)
DATES = [ORIGIN + timedelta(days=i) for i in range(2587)]
DAY_MS = 86_400_000
EPOCH_MS = (ORIGIN - date(1970, 1, 1)).days * DAY_MS
FINAL = {w: (end - ORIGIN).days for w, (_, end) in WINDOWS.items()}
FIRST = {w: (start - ORIGIN).days for w, (start, _) in WINDOWS.items()}
MONDAY = {w: i + (-DATES[i].weekday()) % 7 for w, i in FIRST.items()}
PHASES = ("gap", "buy", "stop", "end")


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def fingerprint(blob):
    return sha256(blob).hexdigest()


def from_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def from_json(path):
    return json.loads(path.read_bytes())


def number(raw, places):
    exact = Decimal(raw) * 10**places
    check(exact > 0 and exact == int(exact), f"invalid positive decimal {raw}")
    return int(exact)


def series(symbol, bars, support):
    check(len(bars) == len(support) == len(DATES), f"incomplete calendar at {symbol}, withhold all outcomes")
    clean = []
    for i, (day, bar, aux) in enumerate(zip(DATES, bars, support, strict=True)):
        label = f"{symbol} {day}"
        check(bar["date"] == day.isoformat(), f"date gap at {label}")
        opening, high, low, close = [number(bar[k], 8) for k in ("open", "high", "low", "close")]
        check(low <= min(opening, close) <= max(opening, close) <= high, f"invalid prices at {label}")
        check(int(aux["open_ms"]) == EPOCH_MS + i * DAY_MS and
              int(aux["close_ms"]) == EPOCH_MS + (i + 1) * DAY_MS - 1, f"invalid time at {label}")
        check(Decimal(aux["volume"]) > 0 and int(aux["trades"]) > 0, f"inactive day at {label}")
        clean.append((opening, low, close))
    return clean


def inputs():
    frozen = from_json(TEAM / "Freeze.json")
    check(frozen["task"] == "PIP-178", "unexpected task")
    for path, expected in frozen["sha256"].items():
        check(fingerprint((TEAM / path).read_bytes()) == expected, f"frozen input changed {path}")
    original = from_json(INPUT / "Source.json")
    check(original["price_rows"] == len(ASSETS) * len(DATES) and original["calendar_days"] == len(DATES), "size")
    for path, expected in original["sources"].items():
        check(frozen["sha256"]["../../three_places/" + path] == expected, f"source mismatch {path}")
    minimum = {r["symbol"][:-4]: number(r["notional"][0]["minNotional"], 6)
               for r in from_json(INPUT / "Reference.json")["market"]}
    check(minimum == {k[:-4]: number(v, 6) for k, v in original["minimum"].items()}, "minimum mismatch")
    vendor = from_json(INPUT / "Requests.json")
    check(sorted(r["symbol"] for r in vendor) == sorted(s + "USDT" for s in ASSETS), "missing series")
    for r in vendor:
        check(r["timeZone"] == "UTC" and r["interval"] == "1d", "non-daily calendar")
        ms = EPOCH_MS
        for part in r["parts"]:
            check(part["startTime"] == ms and part["count"] > 0, "invalid archive segment")
            ms += part["count"] * DAY_MS
            check(part["endTime"] == ms - 1, "segment end")
        check(ms == EPOCH_MS + DAY_MS * len(DATES), "segment count")
    prices = {s: series(s, from_csv(INPUT / "prices" / f"{s}.csv"), from_csv(INPUT / "support" / f"{s}.csv"))
              for s in ASSETS}
    return prices, minimum, frozen


def future(i, offset):
    # Calendar-month arithmetic. A stop on 31 December or 1 December both permit 1 February.
    d = DATES[i]
    year, month = divmod(d.year * 12 + d.month - 1 + offset, 12)
    return (date(year, month + 1, 1) - ORIGIN).days


def sale_price(raw, denominator, bp):
    # Never round gross before the two rate deductions.
    gross = STAKE * raw // denominator
    credit = STAKE * raw * (10000 - bp)**2 // (denominator * 10000**2)
    return gross, credit


def lot_path(bars, i, last, unstopped, bp):
    """Generate an isolated lot's immutable life. Only queued events may affect admissions."""
    entry = bars[i][0]
    marks = []
    for j in range(i, last + 1):
        o, low, close = bars[j]
        if not unstopped and j > i and 20 * o <= 17 * entry:
            phase, ratio, worse = 0, (o, entry), int(20 * o < 17 * entry)
        elif not unstopped and 20 * low <= 17 * entry:
            phase, ratio, worse = 2, (17, 20), 0
        elif j == last:
            phase, ratio, worse = 3, (close, entry), 0
        else:
            marks.append(sale_price(close, entry, bp)[1])
            continue
        gross, credit = sale_price(*ratio, bp)
        return j, phase, gross, credit, worse, tuple(marks)
    raise ValueError(f"unpriced exit for day {i}")


def build_simulator(prices, minimum):
    @cache
    def path(symbol, i, last, unstopped, bp):
        return lot_path(prices[symbol], i, last, unstopped, bp)

    def simulate(basket, window, cost, mode, enforce=False):
        first, last = FIRST[window], FINAL[window]
        n = last - first + 1
        bp, fixed = FEES[cost]
        debit = STAKE + 2 * fixed
        tag = dict(basket="+".join(basket), window=window, cost=cost, mode=mode)
        detailed = basket == FIXED and not enforce
        cash, settled, rejected = START, START, 0
        timeline, active, sold = [], {}, []
        sales, daily, yearly = [], [], []
        # Difference arrays encode close inventory and pre-low exposure separately.
        closing = [0] * (n + 1)
        exposure = [0] * (n + 1)
        proceeds = [0] * n
        closed = [0] * n
        purchases = {s: 0 for s in basket}
        for s in basket:
            heappush(timeline, (MONDAY[window], 1, s))
        while timeline:
            i, phase, symbol = heappop(timeline)
            if i > last:
                break
            if phase == 1:
                check(symbol not in active and len(active) < 3, "duplicate lot")
                if debit > min(820000, cash, settled // 10) or (enforce and STAKE < minimum[symbol]):
                    rejected += 1
                    if mode == "Wait":
                        heappush(timeline, (future(i, 1), 1, symbol))
                    continue
                cash -= debit
                purchases[symbol] += 1
                j, step, raw, credit, worse, marks = path(symbol, i, last, mode == "Hold", bp)
                active[symbol] = i, raw, credit, worse
                heappush(timeline, (j, step, symbol))
                closing[i - first] += 1
                closing[j - first] -= 1
                exposure[i - first] += 1
                exposure[j - first + int(step != 0)] -= 1
                for k, mark in enumerate(marks, i - first):
                    proceeds[k] += mark
            else:
                start, raw, credit, worse = active.pop(symbol)
                cash += credit
                net = credit - debit
                settled += net
                closed[i - first] += net
                sold.append((symbol, i, phase, net, raw - STAKE, credit, worse, purchases[symbol]))
                if detailed:
                    sales.append(dict(**tag, ticker=symbol, entry=DATES[start].isoformat(), exit=DATES[i].isoformat(),
                                      reason=PHASES[phase], stake=STAKE, gross=raw - STAKE, net=net, cash=cash,
                                      costs=raw - STAKE - net, fixed=2 * fixed, credit=credit, realized=settled,
                                      sequence=len(sold), elapsed=i - start, repeat=int(purchases[symbol] > 1)))
                if mode == "Wait" and phase in (0, 2):
                    heappush(timeline, (future(i, 2), 1, symbol))
            check(cash == settled - len(active) * debit and cash >= 0, "cash event inconsistency")
        check(not active and cash == settled and sum(purchases.values()) == len(sold), "unpriced final exit")

        high = current = prior_value = prior_cash = START
        decline, divisor = 0, START
        positions = exposed = held_days = lot_days = close_lot_days = 0
        for k in range(n):
            current += closed[k]
            positions += closing[k]
            exposed += exposure[k]
            check(0 <= positions <= exposed <= 3, "exposure order")
            lot_days += exposed
            held_days += int(exposed > 0)
            close_lot_days += positions
            free = current - positions * debit
            equity = free + proceeds[k]
            if equity > high:
                high = equity
            if (high - equity) * divisor > decline * high:
                decline, divisor = high - equity, high
            if detailed:
                day = DATES[first + k]
                daily.append(dict(**tag, date=day.isoformat(), positions=positions, cash=free, settled=current,
                                  equity=equity, high=high, draw=high - equity, exposed=exposed))
                if k == n - 1 or DATES[first + k + 1].year != day.year:
                    yearly.append(dict(**tag, year=day.year, realized=current - prior_cash, value=equity - prior_value,
                                       held=positions, settled_end=current, equity_end=equity))
                    prior_cash, prior_value = current, equity
        check(current == cash == equity and positions == 0, "calendar reconciliation")
        net = settled - START
        best = max([0] + [s[3] for s in sold])
        years = {y: sum(s[3] for s in sold if DATES[s[1]].year == y)
                 for y in range(DATES[first].year, DATES[last].year + 1)}
        assets = {a: sum(s[3] for s in sold if s[0] == a) for a in basket}
        check(net == sum(years.values()) == sum(assets.values()), "attribution")
        summary = dict(**tag, final=cash, net=net, sales=len(sold), costs=sum(s[4] for s in sold) - net,
                       without_best=net - best, rejected=rejected, stops=sum(s[2] != 3 for s in sold),
                       lot_days=lot_days, held_days=held_days, drawdown_pct=round(100 * decline / divisor, 9),
                       close_lot_days=close_lot_days, gaps=sum(s[2] == 0 for s in sold),
                       worse_opens=sum(s[6] for s in sold), best=best, wins=sum(s[3] > 0 for s in sold),
                       credits=sum(s[5] for s in sold), below_min_buys=sum(STAKE < minimum[s[0]] for s in sold),
                       below_min_sales=sum(s[4] + STAKE < minimum[s[0]] for s in sold),
                       repeat_sales=sum(s[7] > 1 for s in sold), repeat_net=sum(s[3] for s in sold if s[7] > 1),
                       without_best_year=net - max(years.values()), missing_exits=0)
        if detailed:
            for year in yearly:
                check(year["realized"] == years[year["year"]], "annual inconsistency")
        return summary, daily, sales, yearly, {a: net - v for a, v in assets.items()}

    return simulate


def test(prices):
    # Synthetic paths are separate from all scored dates.
    check(DATES[future(DATES.index(date(2020, 1, 1)), 2)] == date(2020, 3, 1), "January first")
    check(DATES[future(DATES.index(date(2024, 12, 31)), 2)] == date(2025, 2, 1), "December end")
    check(DATES[future(DATES.index(date(2024, 2, 1)), 1)] == date(2024, 3, 1), "rejected retry")
    for o, low, phase, gross, worse in [(85, 80, 0, 527000, 0), (70, 50, 0, 434000, 1),
                                        (86, 85, 2, 527000, 0), (86, 86, 3, 620000, 0)]:
        t = lot_path([(100, 96, 101), (o, low, 100)], 0, 1, False, 20)
        check((t[1], t[2], t[4]) == (phase, gross, worse), "threshold failure")
    check(lot_path([(100, 85, 90)], 0, 0, False, 20)[1] == 2, "same-day stop")
    bars = from_csv(INPUT / "prices" / "ADA.csv")
    aux = from_csv(INPUT / "support" / "ADA.csv")
    invalid = [(bars[:-1], aux), (bars, aux[1:]), (bars[:10] + bars[9:10] + bars[11:], aux),
               ([dict(bars[0], low="0")] + bars[1:], aux), (bars, [dict(aux[0], trades="0")] + aux[1:])]
    for a, b in invalid:
        try:
            series("ADA", a, b)
        except ValueError:
            continue
        raise ValueError("invalid source accepted")
    return dict(month_checks=3, stop_checks=5, invalid_inputs=len(invalid))


def csv_bytes(rows):
    handle = StringIO()
    writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return handle.getvalue().encode()


def json_bytes(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()


def verify_hold(rows, filename, key):
    old = [r for r in from_csv(INPUT / filename) if r["mode"] == "Hold" and r["excluded"] == ""]
    index = lambda r: (r["window"], r["cost"], str(r[key]))
    ours = {index(r): r for r in rows if r["mode"] == "Hold"}
    check(len(old) == len(ours) == len({index(r) for r in old}), "hold record count")
    compared = set(old[0]) - {"excluded"}
    for row in old:
        record = ours[index(row)]
        for field in compared:
            check(str(record[field]) == row[field], f"{filename} Hold {index(row)} {field}")
    return dict(rows=len(old), comparisons=len(old) * len(compared), fields=sorted(compared))


def describe(accounts):
    fixed = "+".join(FIXED)
    original = {(r["window"], r["cost"], r["mode"]): r for r in from_json(INPUT / "Accounts.json") if not r["excluded"]}
    by = {(r["window"], r["cost"], r["basket"], r["mode"]): r for r in accounts}
    results, aggregate, all_tests = [], {}, {}
    for w in WINDOWS:
        for c in FEES:
            hold = by[w, c, fixed, "Hold"]
            ref = original[w, c, "Hold"]
            for field in ("final", "net", "sales", "lot_days", "held_days", "without_best", "drawdown_pct"):
                check(hold[field] == ref[field], f"Hold {w} {c} {field}")
            waits = [r for r in accounts if r["window"] == w and r["cost"] == c and r["mode"] == "Wait"]
            wait = by[w, c, fixed, "Wait"]
            tests, nearby = {}, {}
            for r in waits:
                b, v = r["basket"], r["final"]
                flags = dict(cash=v > START, hold=v > by[w, c, b, "Hold"]["final"],
                             once=v > by[w, c, b, "Once"]["final"], keep=v > original[w, c, "Keep"]["final"],
                             without_best=r["without_best"] > 0, hundred=r["sales"] >= 100)
                flags["all_economic"] = all(flags[k] for k in ("cash", "hold", "once", "keep", "without_best"))
                flags["all_comparisons"] = all(flags[k] for k in ("cash", "hold", "once", "keep"))
                tests[b] = flags
                if b != fixed:
                    shared = len(set(b.split("+")) & set(FIXED))
                    group = nearby.setdefault(shared, dict(total=0, ahead=0, tied=0))
                    group["total"] += 1
                    group["ahead"] += int(v > wait["final"])
                    group["tied"] += int(v == wait["final"])
            all_tests[w, c] = tests
            results.append(dict(window=w, cost=c, rank=1 + sum(r["final"] > wait["final"] for r in waits),
                                tied_including_self=sum(r["final"] == wait["final"] for r in waits),
                                median=median(r["final"] for r in waits), max_sales=max(r["sales"] for r in waits),
                                counts={k: sum(t[k] for t in tests.values()) for k in tests[fixed]},
                                fixed_tests=tests[fixed], fixed_wait=wait, neighbors=nearby,
                                fixed_hold=hold["final"], fixed_once=by[w, c, fixed, "Once"]["final"],
                                prior_keep=original[w, c, "Keep"]["final"],
                                prior_replace=original[w, c, "Replace"]["final"]))
    for k in results[0]["counts"]:
        aggregate[k] = sum(all(checks[b][k] for checks in all_tests.values()) for b in tests)
    return dict(cases=results, all_four_cases=aggregate)


def main():
    check(sys.version_info[:2] == (3, 12) and sys.argv[1:] in (["write"], ["check"]), "Python 3.12, write or check")
    prices, minimum, frozen = inputs()
    trials = test(prices)
    simulate = build_simulator(prices, minimum)
    accounts, daily, sales, years, denied, omissions = [], [], [], [], [], []
    for w in WINDOWS:
        for c in FEES:
            for mode in ("Wait", "Once", "Hold"):
                for basket in combinations(ASSETS, 3):
                    r, d, s, y, skip = simulate(basket, w, c, mode)
                    accounts.append(r)
                    if basket == FIXED:
                        daily.extend(d)
                        sales.extend(s)
                        years.extend(y)
                        omissions.append(dict(window=w, cost=c, mode=mode, **skip))
                        minimum_case = simulate(basket, w, c, mode, enforce=True)[0]
                        check(minimum_case["final"] == START and minimum_case["sales"] == 0, "minimum screen")
                        denied.append(minimum_case)
    check(len(accounts) == 2640 and len(daily) == 15156, "account count")
    hold = dict(daily=verify_hold(daily, "Daily.csv", "date"), sales=verify_hold(sales, "Sales.csv", "sequence"))
    results = describe(accounts)
    outputs = {"Accounts.csv": csv_bytes(accounts), "Daily.csv": csv_bytes(daily), "Sales.csv": csv_bytes(sales),
               "Years.csv": csv_bytes(years), "Minimum.csv": csv_bytes(denied), "Omissions.csv": csv_bytes(omissions),
               "Summary.json": json_bytes(results)}
    outputs["Receipt.json"] = json_bytes(dict(task="PIP-178", python=sys.version, tests=trials, prior_hold=hold,
        account_rows=len(accounts), fixed_daily_rows=len(daily), fixed_sales_rows=len(sales),
        archived_days=len(DATES), price_records=len(DATES)*len(ASSETS), method=fingerprint(Path(__file__).read_bytes()),
        freeze=fingerprint((TEAM / "Freeze.json").read_bytes()), inputs=frozen["sha256"],
        files={k: fingerprint(v) for k, v in outputs.items()}))
    for name, blob in outputs.items():
        filename = OUT / name
        if sys.argv[1] == "write":
            with filename.open("xb") as f:
                f.write(blob)
        else:
            check(filename.read_bytes() == blob, f"replay changed {name}")
    print(f"{len(accounts)} accounts, {len(daily)} daily rows, {len(sales)} sales, original Hold matched.")


if __name__ == "__main__":
    main()
