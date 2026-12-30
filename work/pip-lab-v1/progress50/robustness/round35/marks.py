"""PIP-352 fixed-unit proceeds on the original daily calendar. No new trades."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "round29"))
from ceilings import calendar, CASES, PRICES
from opportunities import guard
from stress import decode, pinned, require

PINS = dict(scope="b2b55941c2f66675df10f616422bf1cebdaF3e12b6e2fef1324a86378b97fa0c".lower(),
            receipt="e70f01e5fe2ae451524efd756e7df23950c1f18e7efc499d4631e5481a0ef15c",
            hours="2a00a2c7861a9e3021d656fad15fc878c84c1422455bba79d87a6755e8ee0332",
            rules="92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
            appointments=PRICES)
HOURS = (1, 4, 12, 24)
DOWN, UP, STOP = D(".999"), D("1.001"), D(".85")


class Withheld(ValueError):
    def __init__(self, reason, stamp, row):
        self.detail = dict(issue=reason, hour=stamp, feed=row["execution"], micro=row["micro"],
                           symbol=row["symbol"], decision=row["decision"], outstanding_debit=row["debit"])
        super().__init__(self.detail)


def valid(r, q, price):
    return (price > 0 and price % r["tick"] == q % r["step"] == 0
            and r["minimum"] <= q <= r["maximum"]
            and max(r["min_funds"], r["quote_min"]) <= q*price <= r["quote_max"])


def inspect(row, spec, tape):
    """One traversal, with scheduled sales considered before the hour's low."""
    buy, q, debit = (D(row[k]) for k in ("buy", "units", "debit"))
    fixed = D(row["micro"]) / 1000000
    require(q*buy >= D(".42") and q*buy*UP+fixed == debit <= D(".62")
            and valid(spec, q, buy), "changed original purchase")
    tick, threshold = spec["tick"], buy*STOP
    def bid(level, stamp):
        price = (level * DOWN // tick)*tick
        if not valid(spec, q, price):
            raise Withheld("sale below original limits", stamp, row)
        return price
    def sale(level, stamp, stopped, archived):
        px = bid(level, stamp)
        credit = q * px * DOWN - fixed
        values = dict(sell=px, credit=credit, net=credit-debit, gross=q*(level-entry_open))
        reason = "stop" if stopped else "time"
        if archived:
            require(row["exit"] == stamp and row["reason"] == reason and
                    all(D(row[name]) == value for name, value in values.items()),
                    "disagrees with historical endpoint")
        return dict(exit=stamp, reason=reason, raw_exit=str(level),
                    gap=str(int(stopped and level < threshold)),
                    **{name: row[name] if archived else str(value) for name, value in values.items()})
    start = datetime.fromisoformat(row["entry"])
    outcome = {}
    for elapsed in range(25):
        stamp = (start+timedelta(hours=elapsed)).strftime("%Y-%m-%dT%H:00Z")
        bar = tape.get(stamp)
        if not bar:
            raise Withheld("missing hour", stamp, row)
        op, low, close = bar
        if not all(x.is_finite() for x in bar) or not 0 < low <= min(op, close):
            raise Withheld("invalid bar", stamp, row)
        if elapsed == 0:
            entry_open = op
            require((op*UP/tick).to_integral_value(rounding=ROUND_CEILING)*tick == buy,
                    "incorrect purchase opening")
        if elapsed in HOURS:
            outcome[elapsed] = sale(op, stamp, False, elapsed == 24)
        if elapsed == 24:
            break
        if low <= threshold:
            old = sale(min(threshold, op), stamp, True, True)
            for horizon in HOURS:
                if horizon > elapsed:
                    outcome[horizon] = old.copy()
            break
        bid(close, stamp)
    require(tuple(outcome) == HOURS, "incomplete horizon set")
    return outcome


def terms():
    pinned(HERE / "Scope.md", PINS["scope"])
    folder = ROOT / "ideas/round35/breadth"
    receipt = json.loads(pinned(folder / "Receipt.json", PINS["receipt"]))
    require(receipt["files"]["Hours.csv"] == PINS["hours"] and
            receipt["missing"] == receipt["duplicates"] == 0, "unverified price slice")
    bars = decode(pinned(folder / "Hours.csv", PINS["hours"]))
    require(len(bars) == receipt["rows"], "hour count")
    tapes = {}
    for bar in bars:
        key = bar["feed"], bar["symbol"]
        tape = tapes.setdefault(key, {})
        require(bar["hour"] not in tape, "duplicate hour")
        tape[bar["hour"]] = tuple(D(bar[k]) for k in ("open", "low", "close"))
    rules = ROOT.parent / "teams/quantity_hold/Rules.json"
    require(rules.resolve() == rules and sha256(rules.read_bytes()).hexdigest() == PINS["rules"],
            "lot rules changed")
    specs = {s: {k: D(v) for k, v in r.items()} for s, r in json.loads(rules.read_bytes()).items()}
    return specs, tapes


def signature(r):
    return (r["execution"], r["micro"], r["decision"], r["symbol"], r["entry"],
            D(r["units"]), D(r["buy"]), D(r["debit"]))


def freeze():
    guard()
    specs, tapes = terms()
    _, _, _, _, recorded, _ = calendar()
    unique = {signature(r) for rows in recorded.values() for r in rows}
    return dict(inputs=PINS, program=sha256((HERE/"marks.py").read_bytes()).hexdigest(),
                horizons=list(HOURS), rows={"|".join(key): len(recorded[key]) for key in CASES},
                lots=len(unique), assets=sorted(specs), hours=sum(map(len, tapes.values())))


def mark_all():
    specs, tapes = terms()
    _, _, _, controls, recorded, _ = calendar()
    cache, output, sources = {}, [], Counter()
    for key in CASES:
        for row in recorded[key]:
            ident = signature(row)
            if ident not in cache:
                tag = row["execution"], row["symbol"]
                marks = inspect(row, specs[tag[1]], tapes[tag])
                cache[ident] = marks
                for h in HOURS:
                    mark = marks[h]
                    origin = "recorded_daily" if h == 24 else (
                             "recorded_stop" if mark["reason"] == "stop" else "interim")
                    sources[origin] += 1
                    output.append(dict(feed=tag[0], micro=row["micro"], decision=row["decision"],
                                       symbol=tag[1], entry=row["entry"], units=row["units"],
                                       buy=row["buy"], debit=row["debit"], horizon=h,
                                       **mark, origin=origin))
            row["marks"] = cache[ident]
    return recorded, output, controls, dict(sources)


if __name__ == "__main__":
    guard()
    require(sys.argv[1:] == ["freeze"], "expected freeze")
    raw = (json.dumps(freeze(), indent=2, sort_keys=True)+"\n").encode()
    with (HERE/"Freeze.json").open("xb") as file:
        file.write(raw)
    print(raw.decode(), sha256(raw).hexdigest())
