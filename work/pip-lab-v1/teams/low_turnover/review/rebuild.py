"""Offline chronological reconstruction. Uses neither the saved features nor any lab engine."""
from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import floor, isfinite
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TEST = HERE.parent
LAB = TEST.parent.parent
ROOT_LOCK = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
START = 8_000_000
FEES = dict(standard=(20, 3100), stress=(50, 6200), lower=(10, 310), sale15=(20, 3100))
SEAL = "4a364d8f2e4508ea90fe24e62db6dda6aebcdc960d208f485fa9033069c4410c"
EDGES = {"majors": ("2024-08", "2025-08", "2026-02", "2026-08"),
         "solana": ("2025-01", "2025-12", "2026-06", "2026-12")}


def need(ok, why="audit failure"):
    if not ok:
        raise AssertionError(why)


def digest(path):
    with path.open("rb") as f:
        h = sha256()
        for section in iter(lambda: f.read(1024 * 256), b""):
            h.update(section)
    return h.hexdigest()


def stamp(ym):
    return int(datetime.fromisoformat(ym + "-01").replace(tzinfo=timezone.utc).timestamp())


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d %H:%M")


def stake(balance, fixed):
    # Enumerate whole-cent amounts to cross-check the primary algebraic formula.
    return next((v for v in range(620000, 419999, -10000)
                 if 10 * (v + 2 * fixed) <= balance and v + 2 * fixed <= 820000), 0)


def change(ticket, ratio, bp, fixed, scenario):
    # Retain the specified binary multiplication order for microdollar flooring.
    retained = (10000 - bp) / 10000
    extra = 0.9985 if scenario == "sale15" else 1
    return floor(ticket * (retained ** 2) * ratio * extra) - 2 * fixed - ticket


class Market:
    def __init__(self, group):
        lockfile = LAB / "protocol.json"
        need(digest(lockfile) == ROOT_LOCK, "Round 1 protocol changed")
        inputs = json.loads(lockfile.read_bytes())["data"]["sources"][group]
        info, tape = [LAB / "inputs" / f"{group}.{ext}" for ext in ("json", "bin")]
        need(digest(info) == inputs["json"] and digest(tape) == inputs["bin"], "input hash")
        meta = json.loads(info.read_bytes())
        self.epoch = meta["start"]
        self.names = tuple(meta["symbols"])
        self.hours = meta["hours"]
        need(len(self.names) == 7 and self.names == tuple(sorted(self.names)))
        need(meta["end"] - self.epoch == 3600 * self.hours)
        need(tape.stat().st_size == 56 * len(self.names) * self.hours)
        vals = array("d")
        with tape.open("rb") as stream:
            vals.fromfile(stream, self.hours * 7 * len(self.names))
        if sys.byteorder != "little":
            vals.byteswap()
        self.series = {}
        self.features = {i: {} for i in range(168, self.hours, 6)}
        self.short = {i: {} for i in self.features}
        self.gaps = {}
        for j, sym in enumerate(self.names):
            base = j * self.hours * 7
            stop = base + self.hours * 7
            op, hi, lo, close, vol, n, _ = [vals[base + k:stop:7] for k in range(7)]
            self.series[sym] = op, lo
            # Use a run-length count of consecutive valid hours. Any invalid hour
            # wipes out the eligibility of this name for the next 168 observations.
            valid = absent = 0
            for i in range(self.hours):
                if close[i] == 0:
                    need(op[i] == hi[i] == lo[i] == vol[i] == n[i] == 0)
                    valid = 0
                    absent += 1
                else:
                    need(0 < lo[i] <= min(op[i], close[i]) <= max(op[i], close[i]) <= hi[i])
                    need(isfinite(hi[i]) and n[i] > 0 and vol[i] > 0)
                    valid += 1
                t = i + 1
                if valid >= 168 and t in self.features:
                    ret = close[i] / close[i - 167] - 1
                    recent = close[i] / close[i - 72] - 1
                    self.features[t][sym] = ret, recent
                    self.short[t][sym] = close[i] / close[i - 24] - 1, close[i] / close[i - 6] - 1
            self.gaps[sym] = absent

    def index(self, month):
        diff = stamp(month) - self.epoch
        need(diff % 3600 == 0)
        return diff // 3600

    def when(self, i):
        return self.epoch + i * 3600


@dataclass(frozen=True)
class Purchase:
    sym: str
    hour: int
    principal: int
    entry: float


def choice(observed, short=False):
    if len(observed) < 4:
        return None
    order = [(a if short else a + b / 2, name) for name, (a, b) in observed.items() if a > 0 and b > 0]
    if not order:
        return None
    best = max(s for s, _ in order)
    return min(name for s, name in order if s == best)


def replay(m, first, last, rule, case, excluded=None):
    """Each review precedes the opening trade and any intrahour low at its timestamp."""
    bp, fee = FEES[case]
    short = rule == "momentum"
    duration = 24 if short else 96
    records = m.short if short else m.features
    need(168 <= first < last <= m.hours)
    events, counts, blocked = [], Counter(), set()
    pending = current = unknown = None
    cash = START
    friction = 0
    drawdown = 0
    high = START
    last_sale = {}
    history = []
    for t in range(first, last):
        if t % 6 == 0:
            counts["reviews"] += 1
            seen = {s: pair for s, pair in records[t].items() if s != excluded}
            for s in sorted(blocked.intersection(seen)):
                if max(seen[s]) <= 0:
                    need(t > last_sale[s], "same-hour reset")
                    blocked.remove(s)
                    counts["resets"] += 1
                    history.append((m.when(t), s, "reset"))
            name = choice(seen, short)
            if name:
                counts["signals"] += 1
                if current:
                    counts["overlap"] += 1
                elif t + duration + 1 >= last:
                    counts["window_end"] += 1
                elif name in blocked:
                    counts["blocked"] += 1
                    history.append((m.when(t), name, "blocked"))
                elif stake(cash, fee) == 0:
                    counts["too_small"] += 1
                else:
                    pending = (t + 1, name)
        if pending and pending[0] == t:
            _, sym = pending
            pending = None
            need(current is None and sym not in blocked)
            opening = m.series[sym][0][t]
            if opening > 0:
                ticket = stake(cash, fee)
                need(ticket > 0)
                current = Purchase(sym, t, ticket, opening)
                cash -= ticket + fee
                counts["purchases"] += 1
            else:
                counts["no_entry"] += 1
        if current is None:
            continue
        lot = current
        op, low = m.series[lot.sym]
        if op[t] == 0:
            unknown = (m.when(lot.hour - 1), lot.sym, m.when(lot.hour), m.when(t), lot.principal)
            counts["unpriced"] += 1
            break
        if t - lot.hour == duration:
            why, ratio = "time", op[t] / lot.entry
        elif low[t] <= 0.85 * lot.entry:
            why, ratio = "stop", min(0.85, op[t] / lot.entry)
        else:
            continue
        counts[why] += 1
        gain = change(lot.principal, ratio, bp, fee, case)
        friction += floor(lot.principal * ratio) - lot.principal - gain
        cash += lot.principal + fee + gain
        high = max(high, cash)
        drawdown = max(drawdown, high - cash)
        events.append((m.when(lot.hour - 1), lot.sym, m.when(lot.hour), m.when(t), why,
                       lot.principal, round(ratio, 12), gain, cash))
        last_sale[lot.sym] = t
        if rule == "reset":
            blocked.add(lot.sym)
        current = None
    need(pending is None and (current is None) == (unknown is None))
    settled = sum(x[7] for x in events)
    need(cash == START + settled - (current.principal + fee if current else 0))
    return dict(counts=counts, events=events, closed=settled, terminal=None if unknown else settled,
                unknown=unknown, available=cash, history=history, friction=friction, draw=drawdown)


def passive(m, sym, start, end, principal, case):
    opens = m.series[sym][0]
    entry, exit = opens[start], opens[end - 1]
    net = change(principal, exit / entry, *FEES[case], case) if entry and exit else None
    return dict(symbol=sym, start=m.when(start), end=m.when(end - 1), net=net,
                gaps=opens[start + 1:end - 1].count(0.0))


def summarize(result):
    rows = result["events"]
    asset, month = Counter(), Counter()
    right = -1
    disjoint = 0
    for row in rows:
        asset[row[1]] += row[7]
        month[iso(row[3])[:7]] += row[7]
        if row[0] - 168 * 3600 > right:
            disjoint += 1
            right = row[3]
    def largest(vals):
        positive = [x for x in vals if x > 0]
        best = max(positive, default=0)
        return dict(best=best, positive=sum(positive), without=result["closed"] - best)
    result["concentration"] = dict(sale=largest(row[7] for row in rows),
                                   asset=largest(asset.values()), month=largest(month.values()))
    result["symbols"] = len(asset)
    result["disjoint"] = disjoint


def verify_plan():
    plan = TEST / "plan.json"
    need(digest(plan) == SEAL)
    sealed = json.loads(plan.read_bytes())["sealed"]
    need(digest(TEST / "Protocol.md") == sealed["design"])
    need(digest(TEST / "freeze.py") == sealed["seal_code"])
    for path, expected in sealed["inputs_relative_to_lab"].items():
        need(digest(LAB / path) == expected, path)


def all_paths():
    verify_plan()
    for group, bounds in EDGES.items():
        market = Market(group)
        windows = {"full": (bounds[0], bounds[-1]), "matched": ("2025-02", "2026-08")}
        windows.update(zip(("explore", "validation", "later"), zip(bounds, bounds[1:])))
        for window, (lhs, rhs) in windows.items():
            start, end = market.index(lhs), market.index(rhs)
            for case in FEES:
                refs = [passive(market, n, start + 1, end, 620000, case) for n in market.names]
                for rule in ("fixed", "reset", "momentum"):
                    exclusions = ("",) + (market.names if rule == "reset" else ())
                    for omit in exclusions:
                        result = replay(market, start, end, rule, case, omit)
                        summarize(result)
                        if rule == "reset" and not omit:
                            result["benchmarks"] = refs
                            first = result["events"][0] if result["events"] else result["unknown"]
                            if first:
                                initial = (first[2] - market.epoch) // 3600
                                amount = first[5] if result["events"] else first[-1]
                                result["hold_first"] = passive(market, first[1], initial, end, amount, case)
                        yield (group, window, rule, case, omit), result


def bytestring(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def immutable(filename, payload):
    p = HERE / filename
    if not p.exists():
        with p.open("xb") as stream:
            stream.write(payload)
    need(p.read_bytes() == payload, f"preserve original {filename}")


def main():
    need(sys.version_info[:2] == (3, 12))
    aggregate = {}
    for key, path in all_paths():
        record = {k: v for k, v in path.items() if k not in ("events", "history")}
        record.update(trades_hash=sha256(bytestring(path["events"])).hexdigest(),
                      reset_hash=sha256(bytestring(path["history"])).hexdigest(),
                      sales=len(path["events"]))
        aggregate["|".join(key)] = record
    evidence = dict(design=SEAL, code=digest(HERE / "rebuild.py"), runs=aggregate)
    immutable("independent.json", bytestring(evidence))
    print("Independent reconstruction complete for", len(aggregate), "overlapping scenarios")


if __name__ == "__main__":
    main()
