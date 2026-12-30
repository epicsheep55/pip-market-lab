"""Offline PIP-154 price-signal experiment. Only Python 3.12 standard library."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import struct
import sys
from collections import Counter
from datetime import datetime, UTC
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
ORIGIN = 1719792000
N = 18264
START = 8_000_000
LIMIT = 620_000
SYMBOLS = ("BTC", "ETH")
SLICES = (5, 10, 20, 30, 60, 90, 150, 250, 360)
WINDOWS = (("full", "2024-08", "2026-08"), ("explore", "2024-08", "2025-08"),
           ("validation", "2025-08", "2026-02"), ("later", "2026-02", "2026-08"))
CASES = (("standard", 20, 3100), ("stress", 50, 6200))
FREEZE = "f2f333b94b71c250cf7bc09de33c0b2bf7e6caf0557b65deabea5f6943ba0667"


def demand(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def stamp(i):
    return ORIGIN + i * 3600


def index(month):
    dt = datetime.fromisoformat(month + "-01").replace(tzinfo=UTC)
    return (int(dt.timestamp()) - ORIGIN) // 3600


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def saved(name, data):
    """Immutable outputs. A rerun compares all bytes without replacing the evidence."""
    file = HERE / name
    demand(file.resolve() == file and file.parent == HERE, "output path")
    if not file.exists():
        with file.open("xb") as output:
            output.write(data)
    demand(file.read_bytes() == data, "mismatch in " + name)
    return digest(file)


def json_bytes(doc):
    return (json.dumps(doc, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def csv_bytes(fields, rows):
    body = io.StringIO(newline="")
    writer = csv.writer(body, lineterminator="\n")
    writer.writerow(fields.split())
    writer.writerows(rows)
    return body.getvalue().encode("ascii")


def seal(check_only):
    freeze = HERE / "Freeze.json"
    demand(digest(freeze) == FREEZE, "changed freeze")
    source = json.loads(freeze.read_bytes())
    for path, expected in source["localSHA256"].items():
        demand(digest(HERE / path) == expected, "changed " + path)
    files = {name: digest(HERE / name) for name in ("Freeze.json", "replay.py")}
    code = HERE / "Code.json"
    if not check_only and not code.exists():
        saved("Code.json", json_bytes({"sha256": files, "utc": datetime.now(UTC).isoformat()}))
    demand(json.loads(code.read_bytes())["sha256"] == files, "code seal mismatch")


def market():
    meta = json.loads((ROOT / "inputs/majors.json").read_bytes())
    protocol = json.loads((ROOT / "protocol.json").read_bytes())["data"]
    demand(protocol["spec"] == digest(ROOT / "Study.md"), "study")
    for ext in ("json", "bin"):
        demand(protocol["sources"]["majors"][ext] == digest(ROOT / ("inputs/majors." + ext)), ext)
    demand(meta["start"] == ORIGIN and meta["end"] == stamp(N) and meta["hours"] == N, "clock")
    raw = (ROOT / "inputs/majors.bin").read_bytes()
    row = struct.Struct("<7d")
    demand(len(raw) == N * len(meta["symbols"]) * row.size, "binary dimensions")
    prices = {}
    for symbol in (*SYMBOLS, "SOL"):
        offset = N * row.size * meta["symbols"].index(symbol + "USDT")
        bars = []
        for o, h, low, c, q, n, buy in row.iter_unpack(raw[offset:offset + N * row.size]):
            if not any((o, h, low, c, q, n, buy)):
                bars.append(None)
                continue
            demand(all(math.isfinite(x) for x in (o, h, low, c, q, n, buy)), "invalid data")
            demand(0 < low <= min(o, c) <= max(o, c) <= h and 0 <= buy <= q and q > 0
                   and n > 0 and n.is_integer(), "bad bar")
            bars.append((o, low, c))
        prices[symbol] = bars
    return prices


def channels(closes, length):
    """Precompute bounds using exactly L prior closes. No state crosses replay windows."""
    out = [None] * len(closes)
    for j in range(length, len(closes)):
        earlier = closes[j-length:j]
        if None in earlier or closes[j] is None:
            continue
        hi, lo = max(earlier), min(earlier)
        out[j] = (hi, lo, (hi + lo) / 2, closes[j])
    return out


def current_state(bounds, start, end):
    direction = 0
    stop = 0.0
    for j in range(start, end):
        hi, lo, mid, close = bounds[j]
        if direction == 1:
            if mid > stop:
                stop = mid
            if close < stop:
                direction = 0
        elif direction == -1:
            if mid < stop:
                stop = mid
            if close > stop:
                direction = 0
        if direction != 1 and close > hi:
            direction, stop = 1, mid
        elif direction != -1 and close < lo:
            direction, stop = -1, mid
    return direction


def gate(score, change):
    return score >= 5 or (score >= 3 and change >= -1.0)


def signal_series(bars, left, right):
    close = [bars[h+3][2] if all(bars[h:h+4]) else None for h in range(0, len(bars), 4)]
    bounds = {n: channels(close, n) for n in SLICES if n + 1 <= 300}
    for d in range(left, right, 4):
        end = d // 4
        if end < 300:
            yield ("warmup",) + (None,) * 7
            continue
        if None in close[end-300:end]:
            yield ("missing",) + (None,) * 7
            continue
        states = [current_state(channel, end-300+n, end) for n, channel in bounds.items()]
        up, down = states.count(1), states.count(-1)
        score = up - down
        a, b = bars[d-25][2], bars[d-1][2]
        change = ((b - a) / a) * 100
        extreme = int(b >= max(close[end-60:end]))
        yield ("ready", len(states), up, down, score, change, extreme, int(gate(score, change)))


def choose(pair):
    if any(x[0] != "ready" for x in pair.values()):
        return None
    eligible = [name for name in SYMBOLS if pair[name][7]]
    return max(eligible, key=lambda name: (pair[name][4], pair[name][6]), default=None)


def calendar(prices):
    first = index("2024-08")
    series = {s: signal_series(prices[s], first, N) for s in SYMBOLS}
    timeline, rows = {}, []
    for d in range(first, N, 4):
        pair = {s: next(series[s]) for s in SYMBOLS}
        lead = choose(pair)
        timeline[d] = pair, lead
        for s, values in pair.items():
            rows.append((stamp(d), s, *values, int(lead == s) if values[0] == "ready" else None))
    return timeline, rows


def ticket(cash, charge):
    size = min(LIMIT, ((min(820_000, cash // 10) - 2 * charge) // 10000) * 10000)
    return size if size >= 420_000 else 0


def credit(size, bp, charge, ratio):
    return math.floor(size * ((10000 - bp) / 10000) ** 2 * ratio) - charge


def buy_and_hold(bars, start, end, size, bp, charge):
    if not all(bars[start:end]):
        return None
    return credit(size, bp, charge, bars[end-1][0] / bars[start][0]) - size - charge


def stops_at(bar, entry_price):
    return min(0.85, bar[0] / entry_price) if bar[1] <= 0.85 * entry_price else None


def walk(prices, timeline, window, left, right, case, bp, fee):
    cash = peak = START
    draw = 0
    trades = []
    exposure = None
    order = None
    first = None
    missing = None
    audit = Counter(dict.fromkeys(("decisions", "warmup", "missing_history", "ranked", "both",
                                   "positive_choice", "busy", "positive_while_busy", "too_small",
                                   "late", "no_entry", "bought", "flat_no_choice"), 0))
    for t in range(left, right):
        if t % 4 == 0:
            pair, choice = timeline[t]
            audit["decisions"] += 1
            if any(sig[0] == "warmup" for sig in pair.values()):
                audit["warmup"] += 1
            elif any(sig[0] != "ready" for sig in pair.values()):
                audit["missing_history"] += 1
            else:
                audit["ranked"] += 1
                audit["both"] += int(all(sig[7] for sig in pair.values()))
            audit["positive_choice"] += int(choice is not None)
            if exposure:
                audit["busy"] += 1
                audit["positive_while_busy"] += int(choice is not None)
                held = pair[exposure["symbol"]]
                if held[0] != "ready":
                    missing = {"when": stamp(t), "kind": "exit_signal", "holding": exposure}
                    break
                if held[4] <= 0:
                    exposure["due"] = t + 1
                    exposure["why"] = "trend"
            elif choice is None:
                audit["flat_no_choice"] += 1
            elif t + 1 >= right - 1:
                audit["late"] += 1
            else:
                size = ticket(cash, fee)
                if not size:
                    audit["too_small"] += 1
                else:
                    order = (t+1, choice, size, pair[choice][4])
        if order and order[0] == t:
            _, symbol, size, score = order
            order = None
            entry = prices[symbol][t]
            if not entry:
                audit["no_entry"] += 1
                continue
            demand(not exposure and size+2*fee <= min(820_000, cash // 10), "capacity")
            audit["bought"] += 1
            cash -= size + fee
            exposure = dict(symbol=symbol, start=t, price=entry[0], size=size,
                            score=score, due=right-1, why="boundary")
            if first is None:
                first = symbol, t, size
        if not exposure:
            continue
        p = exposure
        bar = prices[p["symbol"]][t]
        if bar is None:
            missing = {"when": stamp(t), "kind": "open" if t == p["due"] else "held",
                       "holding": p}
            break
        if t == p["due"]:
            why, ratio = p["why"], bar[0] / p["price"]
        else:
            why, ratio = "stop", stops_at(bar, p["price"])
            if ratio is None:
                continue
        size = p["size"]
        proceeds = credit(size, bp, fee, ratio)
        cash += proceeds
        net = proceeds - size - fee
        gross = math.floor(size * ratio) - size
        peak = max(peak, cash)
        draw = max(draw, peak - cash)
        trades.append((window, case, stamp(p["start"]-1), p["symbol"], stamp(p["start"]), stamp(t),
                       why, p["score"], size, size + fee, proceeds, gross, net, cash))
        exposure = None
    demand(order is None and bool(missing) == bool(exposure), "unfinished event")
    closed_net = sum(x[12] for x in trades)
    demand(cash == START + closed_net - (exposure["size"] + fee if exposure else 0), "cash")
    demand(audit["bought"] == len(trades) + int(bool(missing)), "closed lots")
    demand(audit["ranked"]+audit["warmup"]+audit["missing_history"] == audit["decisions"], "coverage")
    controls = {s: buy_and_hold(prices[s], left+1, right, LIMIT, bp, fee) for s in (*SYMBOLS, "SOL")}
    controls["first"] = buy_and_hold(prices[first[0]], first[1], right, first[2], bp, fee) if first else None
    by_symbol = {s: {"sales": sum(x[3] == s for x in trades),
                     "net": sum(x[12] for x in trades if x[3] == s)} for s in SYMBOLS}
    best = max((x[12] for x in trades), default=None)
    boundaries = sum(x[6] == "boundary" for x in trades)
    fixed = 2 * fee * len(trades)
    gross = sum(x[11] for x in trades)
    result = dict(window=window, case=case, bp=bp, fee=fee, left_utc=stamp(left), end_exclusive_utc=stamp(right),
                  sales=len(trades), wins=sum(x[12] > 0 for x in trades), stops=sum(x[6] == "stop" for x in trades),
                  gross_wins=sum(x[11] > 0 for x in trades), boundaries=boundaries,
                  ordinary_or_stop=len(trades)-boundaries, buy_debits=sum(x[9] for x in trades),
                  sale_credits=sum(x[10] for x in trades), fixed=fixed, other_cost=gross-closed_net-fixed,
                  cash=cash, gross=gross, net=None if missing else closed_net, closed_net=closed_net,
                  draw=draw, best=best, without_best=closed_net-best if len(trades)>1 else None,
                  by_symbol=by_symbol, controls=controls, first_symbol=first[0] if first else None,
                  first_entry=stamp(first[1]) if first else None, audit=dict(audit), unresolved=missing)
    demand(result["sale_credits"] - result["buy_debits"] == closed_net, "proceeds")
    return result, trades


def verdict(paths, window):
    normal, stress = [p for p in paths if p["window"] == window]
    controls = normal["controls"]
    net = normal["net"]
    tests = dict(enough_sales=normal["ordinary_or_stop"] >= 100,
                 complete=all(p["net"] is not None and None not in p["controls"].values()
                              for p in (normal, stress)),
                 beats_cash=net is not None and net > 0,
                 beats_every_hold=net is not None and all(x is not None and net > x for x in controls.values()),
                 positive_without_best=(normal["without_best"] or 0) > 0, positive_stress=(stress["net"] or 0) > 0)
    return dict(window=window, checks=tests, passes=all(tests.values()))


def fixtures():
    checks = []
    def test(name, condition):
        demand(condition, name)
        checks.append(name)
    def state(seq):
        return current_state(channels(seq, 2), 2, len(seq))
    test("strict breakout", state([8, 12, 12]) == 0)
    test("long equality at trailing threshold survives", state([8, 12, 14, 13]) == 1)
    test("strictly below stop but inside channel is flat", state([8, 12, 14, 12.5]) == 0)
    test("same bar reverses component", state([8, 12, 14, 5]) == -1)
    test("buy only at gate", gate(3, -1.0) and not gate(4, -1.01) and gate(5, -5) and not gate(-8, 7))
    rising = [(i+1., i+1., i+1.) for i in range(1204)]
    s = next(signal_series(rising, 1200, 1204))
    test("300 closes enable eight components", s[1:5] == (8, 8, 0, 8))
    alt = list(rising)
    alt[1200:] = [None]*4
    test("decision excludes current and future bars", next(signal_series(alt, 1200, 1204)) == s)
    alt[0] = None
    test("one missing warm hour blocks score", next(signal_series(alt, 1200, 1204))[0] == "missing")
    weak = ("ready", 8, 3, 0, 3, 1, 0, 1)
    strong = ("ready", 8, 3, 0, 3, 1, 1, 1)
    flat = ("ready", 8, 0, 0, 0, 0, 0, 0)
    test("extreme tie then BTC", choose({"BTC": weak, "ETH": strong}) == "ETH" and
         choose({"BTC": strong, "ETH": strong}) == "BTC")
    test("stake boundaries", ticket(START, 3100) == LIMIT and ticket(4_262_000, 3100) == 420000
         and ticket(4_261_999, 3100) == 0 and ticket(5_000_000, 6200) == 480000)
    test("worse opening gap", stops_at((80, 65, 75), 100) == 0.8)
    test("touch counts", stops_at((96, 85, 91), 100) == 0.85)
    base = {s: [(100., 98., 99.)]*8 for s in (*SYMBOLS, "SOL")}
    clock = {0: ({"BTC": weak, "ETH": flat}, "BTC"), 4: ({"BTC": flat, "ETH": strong}, "ETH")}
    def probe(btc):
        return walk({**base, "BTC": btc}, clock, "fixture", 0, 8, "standard", 20, 3100)
    bars = list(base["BTC"])
    bars[5] = (100., 50., 80.)
    result, rows = probe(bars)
    test("one-hour delays and ignored low at sale open", len(rows) == 1 and rows[0][4:7] == (stamp(1), stamp(5), "trend"))
    test("busy decision does not switch", result["audit"]["positive_while_busy"] == 1 and result["sales"] == 1)
    bars[5] = None
    result, rows = probe(bars)
    test("unpriced exit retains cash debit", result["net"] is None and result["cash"] == START-LIMIT-3100 and not rows)
    bars[2] = None
    test("missing held hour halts", probe(bars)[0]["unresolved"]["when"] == stamp(2))
    bars[1] = None
    result, rows = probe(bars)
    test("missing entry cancels at no cost", result["audit"]["no_entry"] == 1 and rows[0][3] == "ETH"
         and rows[0][6] == "boundary" and rows[0][13] == START + rows[0][12])
    return checks


def run():
    checks = fixtures()
    prices = market()
    series, rows = calendar(prices)
    files = {}
    files["Calendar.csv"] = saved("Calendar.csv", csv_bytes(
        "decision symbol status slices long short score change24_pct extreme qualified selected", rows))
    ledgers = []
    paths = []
    for window, left, right in WINDOWS:
        for case, bp, charge in CASES:
            result, trades = walk(prices, series, window, index(left), index(right), case, bp, charge)
            paths.append(result)
            ledgers.extend(trades)
    files["Sales.csv"] = saved("Sales.csv", csv_bytes(
        "window case decision symbol entry sale reason score stake buy_debit sale_credit gross_pnl net_pnl cash", ledgers))
    decisions = [verdict(paths, w) for w in ("validation", "later")]
    report = dict(units="integer millionths of one USD and UTC Unix seconds", paths=paths,
                  decision=decisions, passes=all(x["passes"] for x in decisions), fixtures=checks,
                  missing_hours={key: values.count(None) for key, values in prices.items()})
    files["Results.json"] = saved("Results.json", json_bytes(report))
    files["Code.json"] = digest(HERE / "Code.json")
    saved("Receipt.json", json_bytes(dict(sha256=files, repeated_scenario_sale_rows=len(ledgers),
                                         unique_decision_times=len(series), calendar_rows=len(rows))))
    print("window case sales wins stops boundaries gross net cash controls")
    for p in paths:
        print(*(p[k] for k in "window case sales wins stops boundaries gross net cash controls".split()))
    print(len(checks), "synthetic checks passed. Historical criterion met:", report["passes"])


if __name__ == "__main__":
    demand(sys.version_info[:2] == (3, 12), "use Python 3.12")
    demand(sys.argv[1:] in (["seal"], ["check"], ["run"]), "choose seal, check or run")
    if sys.argv[1] == "check":
        print(len(fixtures()), "synthetic checks passed")
    elif sys.argv[1] == "seal":
        seal(False)
        print("Sealed method and inputs. No prices scored.")
    else:
        seal(True)
        run()
