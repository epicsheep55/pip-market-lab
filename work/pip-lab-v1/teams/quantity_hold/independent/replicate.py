"""Independent PIP-215 calculator. Only the explicit score command opens bar files."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from decimal import Decimal as D, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, getcontext
from math import isfinite, sqrt
from pathlib import Path
import platform
from statistics import fmean
import sys
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
SNAPSHOT = ROOT.parents[1] / "spot_fit_213"
SYMBOLS = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
HOUR = 3600
DAY = 24 * HOUR
STEP = DAY // 4
FEE = D("0.001")
LOSS = D("0.85")
MIN_PRINCIPAL = D("0.42")
STARTING = D("8")
getcontext().prec = 72


def midnight(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp())


START, FEB, AUG, DEC, END = map(midnight, (
    "2025-08-01", "2026-02-01", "2026-08-01", "2026-12-01", "2026-12-28"))
WARM = START - 7 * DAY
WINDOWS = dict(first=(START, FEB), second=(FEB, AUG), third=(AUG, DEC),
               prior=(START, DEC), december=(DEC, END), all=(START, END))


def verify(condition, detail):
    if not condition:
        raise ValueError(detail)


def utc_now():
    return datetime.now(UTC).isoformat()


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(obj, out, default=str, sort_keys=True, allow_nan=False,
                  indent=None if path.name == "Replica.json" else 2)
        out.write("\n")


class Bar(NamedTuple):
    opening: D
    low: D
    close: D


class Bounds(NamedTuple):
    step: D
    tick: D
    min_base: D
    max_base: D
    min_value: D
    max_value: D


def load_rules():
    raw = json.loads((SNAPSHOT / "kucoin_rules.json").read_bytes())
    tape = json.loads((SNAPSHOT / "kucoin_quotes.json").read_bytes())
    verify(raw["status"] == tape["status"] == 200, "incomplete saved snapshot")
    quotes = {r["symbol"]: r for r in tape["items"]}
    verify(len(quotes) == len(tape["items"]) == len(raw["items"]) == len(SYMBOLS), "membership")
    table = {}
    for r in raw["items"]:
        coin = r["baseCurrency"]
        pair = coin + "-USDT"
        verify(r["enableTrading"] and r["symbol"] == pair and
               r["feeCurrency"] == r["quoteCurrency"] == "USDT", pair)
        verify(D(quotes[pair]["takerFeeRate"]) == FEE and
               D(quotes[pair]["takerCoefficient"]) == D(r["takerFeeCoefficient"]) == 1, pair)
        lot = D(r["baseIncrement"])
        tick = D(r["priceIncrement"])
        # All seven quantities and ticks are powers of ten. Quantize is exact for this table.
        verify(all(s.normalize().as_tuple().digits == (1,) and s > 0 for s in (lot, tick)), pair)
        table[coin] = Bounds(lot, tick, D(r["baseMinSize"]), D(r["baseMaxSize"]),
                             max(D(r["quoteMinSize"]), D(r["minFunds"])), D(r["quoteMaxSize"]))
    verify(tuple(sorted(table)) == SYMBOLS, "wrong universe")
    return table


def parse_hours(raw, start, end):
    reader = csv.reader(io.StringIO(raw.decode("ascii"), newline=""), strict=True)
    verify(next(reader) == "epoch open high low close volume turnover".split(), "header")
    values = {}
    invalid = []
    previous = start - HOUR
    for i, record in enumerate(reader, 2):
        verify(len(record) == 7 and record[0].isascii() and record[0].isdigit(), f"row {i}")
        t = int(record[0])
        verify(previous < t < end and t >= start and t % HOUR == 0, f"bad UTC epoch {i}")
        previous = t
        try:
            nums = list(map(D, record[1:]))
        except InvalidOperation:
            invalid.append(t)
            continue
        if not all(a.is_finite() and a > 0 for a in nums):
            invalid.append(t)
            continue
        verify(all(isfinite(float(a)) and float(a) > 0 for a in nums), f"outside binary64 {i}")
        o, h, l, c, _, _ = nums
        if not l <= min(o, c) <= max(o, c) <= h:
            invalid.append(t)
            continue
        values[t] = Bar(o, l, c)
    absent = sorted(set(range(start, end, HOUR)).difference(values, invalid))
    return values, dict(valid=len(values), invalid=invalid, missing=absent)


def load_archive(expected):
    verify(tuple(sorted(expected)) == SYMBOLS, "expected one SHA-256 per symbol")
    by_coin = {}
    audit = {}
    for coin in SYMBOLS:
        source = LAB / "venue_public" / (coin + ".csv")
        if not source.exists():
            verify(expected[coin] is None, f"{coin} not supplied")
            raw = b"epoch,open,high,low,close,volume,turnover\n"
        else:
            raw = source.read_bytes()
            verify(hashlib.sha256(raw).hexdigest() == expected[coin], f"input changed: {coin}")
        by_coin[coin], audit[coin] = parse_hours(raw, WARM, END)
    return by_coin, audit


class Features(NamedTuple):
    ret24: float
    ret6: float
    z: float
    rsi: float


def features(prices):
    # prices are the 25 most recent closes, oldest to newest, after a 168-hour gate.
    center = fmean(prices[1:])
    deviation = sqrt(fmean((p - center) ** 2 for p in prices[1:]))
    delta = [b - a for a, b in zip(prices[-15:], prices[-14:])]
    movement = sum(map(abs, delta))
    return Features(prices[-1] / prices[0] - 1,
                    prices[-1] / prices[-7] - 1,
                    (prices[-1] - center) / deviation if deviation else 0.0,
                    sum(x for x in delta if x > 0) / movement if movement else 0.5)


def nominee(eligible):
    positive = sum(rec.ret24 > 0 for rec in eligible.values())
    if positive * 5 >= len(eligible) * 3:
        pool = [(-v.ret24, k) for k, v in eligible.items() if min(v.ret24, v.ret6) > 0]
    elif positive * 5 <= len(eligible) * 2:
        pool = [(v.z, k) for k, v in eligible.items() if v.z < -1.75 and v.rsi < .4]
    else:
        return None
    return min(pool)[1] if pool else None


def nominations(history, start=START, end=END):
    # Omit keys for invalid history. An explicit None means a valid review abstained.
    schedules = {exclusion: {} for exclusion in (*SYMBOLS, None)}
    consecutive = 0
    for hour in range(start - 168 * HOUR, end, HOUR):
        if hour >= start and hour % STEP == 0 and consecutive >= 168:
            recent = range(hour - 25 * HOUR, hour, HOUR)
            group = {c: features([float(history[c][t].close) for t in recent]) for c in SYMBOLS}
            for exclusion in schedules:
                keep = {k: v for k, v in group.items() if k != exclusion}
                schedules[exclusion][hour] = nominee(keep)
        consecutive = consecutive + 1 if all(hour in history[c] for c in SYMBOLS) else 0
    return schedules


class Purchase(NamedTuple):
    units: D
    price: D
    debit: D


class Direction:
    def __init__(self, bounds, bp, kind):
        self.bounds = bounds
        self.move = D(bp) / 10000
        self.lots = kind != "frac"

    def proceeds(self, units, reference):
        b = self.bounds
        quote = (reference * (1 - self.move)).quantize(b.tick, rounding=ROUND_FLOOR)
        gross = units * quote
        if quote <= 0 or (self.lots and not (
            b.min_value <= gross <= b.max_value and
            b.min_base <= units <= b.max_base and units % b.step == 0)):
            return None
        return quote, gross * (1 - FEE)

    def buy(self, cash, reference):
        b = self.bounds
        quote = (reference * (1 + self.move)).quantize(b.tick, rounding=ROUND_CEILING)
        limit = min(D(".62"), D(".82"), cash / 10)
        if limit < MIN_PRINCIPAL * (1 + FEE):
            return None
        if self.lots:
            # Integer lot count, independent of quantity × price approximations.
            lots = limit // (quote * b.step * (1 + FEE))
            units = lots * b.step
            amount = units * quote
            if not (b.min_base <= units <= b.max_base and b.min_value <= amount <= b.max_value):
                return None
            debit = amount * (1 + FEE)
        else:
            amount = limit / (1 + FEE)
            units = amount / quote
            debit = limit
        if amount < MIN_PRINCIPAL or self.proceeds(units, LOSS * quote) is None:
            return None
        verify(0 < debit <= limit, "invalid actual debit")
        return Purchase(units, quote, debit)


class Decline:
    def __init__(self):
        self.high = STARTING
        self.worst = D(0)

    def note(self, amount):
        self.high = max(self.high, amount)
        self.worst = max(self.worst, self.high - amount)


def simulate(history, spec, picks, window, bp, kind):
    start, end = window
    passive = kind == "sol"
    market = {s: Direction(b, bp, kind) for s, b in spec.items()}
    completed = []
    liquid = STARTING
    frozen = None
    settled = Decline()
    marked = Decline()
    booked = D(0)
    counts = dict.fromkeys((
        "wins", "stops", "reviews", "signals", "busy", "late",
        "missed_history", "missed_entry", "rejected_close", "rejected_open", "missing_marks"), 0)
    for decision in ([start] if passive else range(start, end, STEP)):
        counts["reviews"] += 1
        if not passive and decision not in picks:
            counts["missed_history"] += 1
            continue
        coin = "SOL" if passive else picks[decision]
        if coin is None:
            continue
        counts["signals"] += 1
        if completed and completed[-1][3] >= decision:
            counts["busy"] += 1
            continue
        entry = decision + HOUR
        due = end - HOUR if passive else entry + DAY
        if due >= end:
            counts["late"] += 1
            continue
        spot = market[coin]
        tape = history[coin]
        prev = decision - HOUR
        if prev not in tape:
            verify(passive, "missing previous close after successful warmup")
            counts["missed_history"] += 1
            frozen = prev
            break
        if spot.buy(liquid, tape[prev].close) is None:
            counts["rejected_close"] += 1
            if passive:
                frozen = prev
                break
            continue
        if entry not in tape:
            counts["missed_entry"] += 1
            if passive:
                frozen = entry
                break
            continue
        order = spot.buy(liquid, tape[entry].opening)
        if order is None:
            counts["rejected_open"] += 1
            if passive:
                frozen = entry
                break
            continue
        units, paid, debit = order
        liquid -= debit
        threshold = LOSS * paid
        for hour in range(entry, due + HOUR, HOUR):
            row = tape.get(hour)
            if row is None:
                frozen = hour
                break
            if hour == due:
                reference, reason = row.opening, "time"
            elif not passive and row.low <= threshold:
                reference, reason = min(threshold, row.opening), "stop"
            else:
                mark = spot.proceeds(units, row.close)
                if mark is None:
                    counts["missing_marks"] += 1
                else:
                    marked.note(liquid + mark[1])
                continue
            sale = spot.proceeds(units, reference)
            if sale is None:
                frozen = hour
                break
            sold, credit = sale
            gain = credit - debit
            liquid += credit
            booked += gain
            counts["wins"] += int(gain > 0)
            counts["stops"] += int(reason == "stop")
            verify(abs(liquid - (STARTING + booked)) < D("1e-60"), "cash conservation")
            settled.note(liquid)
            marked.note(liquid)
            completed.append([decision, coin, entry, hour, reason, units, paid, sold,
                              debit, credit, gain, liquid])
            break
        if frozen is not None:
            break
    verify(settled.worst <= marked.worst, "hourly path missing a settlement")
    return dict(**counts, sales=completed, closed_net=booked, unresolved=frozen,
                settled_dd=settled.worst, marked_dd=marked.worst,
                cash=liquid if frozen is None else None, net=booked if frozen is None else None)


def challenges(history, spec, schedules, window, bp, kind, record):
    record.update(best_d=None, best_asset=None, no_best=None, rerank=None)
    if record["unresolved"] is not None:
        return
    rows = record["sales"]
    profitable = [r for r in rows if r[10] > 0]
    if profitable:
        remove = max(profitable, key=lambda r: r[10])[0]
        record["best_d"] = remove
        # Only dates actually bought on the source calendar can be reconsidered.
        calendar = {r[0]: r[1] for r in rows if r[0] != remove}
        fixed = simulate(history, spec, calendar, window, bp, kind)
        record["no_best"] = fixed["cash"]
    aggregated = {s: sum((r[10] for r in rows if r[1] == s), D(0)) for s in SYMBOLS}
    winner = max(SYMBOLS, key=aggregated.get)
    if aggregated[winner] > 0:
        record["best_asset"] = winner
        record["rerank"] = simulate(history, spec, schedules[winner], window, bp, kind)


def compute(history, specs):
    schedules = nominations(history)
    accounts = {}
    for label, window in WINDOWS.items():
        for bp in (0, 10, 40):
            for kind in ("lot", "frac", "sol"):
                outcome = simulate(history, specs, schedules[None], window, bp, kind)
                if kind != "sol":
                    challenges(history, specs, schedules, window, bp, kind, outcome)
                accounts[f"{label}/{bp}/{kind}"] = outcome
    return accounts


def fixed_files():
    sources = {
        "replicate.py": ROOT / "replicate.py",
        "fixtures.py": ROOT / "fixtures.py",
        "Challenge.md": ROOT / "Challenge.md",
        "Tested.json": ROOT / "Tested.json",
        "../Plan.md": ROOT.parent / "Plan.md",
        "../Schema.md": ROOT.parent / "Schema.md",
        "../../spot_fit_213/kucoin_rules.json": SNAPSHOT / "kucoin_rules.json",
        "../../spot_fit_213/kucoin_quotes.json": SNAPSHOT / "kucoin_quotes.json",
        "../../net_hold/Plan.md": ROOT.parents[1] / "net_hold" / "Plan.md",
        "../../../engine/rules.py": LAB / "engine" / "rules.py",
    }
    return {name: digest(src) for name, src in sources.items()}


def main():
    verify(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=("seal", "score"))
    cli.add_argument("--sha", type=Path, help="JSON mapping bare ticker to approved SHA-256")
    cli.add_argument("--out", default="original", help="new output folder under independent/")
    args = cli.parse_args()
    verify(args.out.isidentifier() and args.out.isascii(), "unsafe run label")
    start = utc_now()
    sealed = ROOT / "Seal.json"
    if args.mode == "seal":
        verify(args.sha is None, "no bar inputs before sealing")
        verify(json.loads((ROOT / "Tested.json").read_text())["passed"], "tests must pass")
        write(sealed, dict(frozen=utc_now(), python=platform.python_version(), sources=fixed_files()))
        print("Sealed", digest(sealed))
        return
    verify(args.sha is not None, "approved hashes required before reading bars")
    verify(json.loads(sealed.read_text())["sources"] == fixed_files(), "changed calculation")
    specs = load_rules()
    hashes = json.loads(args.sha.read_bytes())
    out = ROOT / args.out
    out.mkdir()
    write(out / "Started.json", dict(start=start, files=hashes, seal_sha=digest(sealed)))
    try:
        history, audit = load_archive(hashes)
        write(out / "Coverage.json", audit)
        result = compute(history, specs)
        write(out / "Replica.json", result)
        verify(len(result) == 54 and json.loads(sealed.read_text())["sources"] == fixed_files(),
               "unexpected account count or source change")
        receipt = dict(start=start, end=utc_now(), seal_sha=digest(sealed), inputs=hashes,
                       outputs={f.name: digest(f) for f in out.glob("*.json")},
                       paths=len(result), reranked=sum(bool(v.get("rerank")) for v in result.values()),
                       python=platform.python_version())
        write(out / "Receipt.json", receipt)
        print("Independent receipt", digest(out / "Receipt.json"))
    except Exception as exc:
        write(out / "Failure.json", dict(at=utc_now(), error=repr(exc)))
        raise


if __name__ == "__main__":
    main()
