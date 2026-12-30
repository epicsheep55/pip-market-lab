"""PIP-434. Only the four fixed ZEC sales. Exact rational accounting, no totals."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path


STUDY = Path(__file__).resolve().parents[3] / "ideas/round59"
D = datetime.fromisoformat("2025-10-08T18:00Z")
H = timedelta(hours=1)
FEEDS = ("kucoin", "binance")


def _pinned(path, pin):
    b = path.read_bytes()
    assert sha256(b).hexdigest() == pin
    return b


def _clock(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def _text(q):
    with localcontext(prec=60):
        value = format(Decimal(q.numerator) / q.denominator, "f")
    assert F(value) == q
    return value


def _hours(raw, ends):
    selected = {f: {} for f in FEEDS}
    for line in raw.splitlines():
        if b",ZEC,2025-10-" not in line:
            continue
        feed, coin, hour, *fields = line.decode("ascii").split(",")
        if not _clock(D - H) <= hour <= ends[feed]:
            continue
        assert coin == "ZEC" and hour not in selected[feed]
        op, low, close = map(F, fields)
        assert 0 < low <= min(op, close)
        selected[feed][hour] = op, low, close
    for feed, tape in selected.items():
        n = int((datetime.fromisoformat(ends[feed]) - D) // H)
        assert 1 <= n <= 73
        assert list(tape) == [_clock(D + i * H) for i in range(-1, n + 1)]
    return selected


def check():
    assert __debug__
    seal = "94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167"
    frozen = json.loads(_pinned(STUDY / "Freeze.json", seal))
    release = json.loads(_pinned(STUDY / "Release.json",
        "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3"))
    assert release["freeze"] == seal
    assert frozen["plan"] == "7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89"
    plan = _pinned(STUDY / "Plan.md", frozen["plan"])
    assert b"0.1% adverse adjustment" in plan and b"0.1% commission each way" in plan
    assert frozen["normal_hold_hours"] == 72 and frozen["extra_per_side"] == [0, 200]
    assert F(frozen["stop"]) == F(85, 100)
    path = "teams/quantity_hold/Rules.json"
    rule = json.loads(_pinned(STUDY.parents[2] / path, frozen["inputs"][path]))["ZEC"]
    tick, step = F(rule["tick"]), F(rule["step"])
    assert (tick, step) == (F(".001"), F(".0001"))
    pin = release["files"]["Sales.csv"]
    assert pin == "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f"
    lines = _pinned(STUDY / "Sales.csv", pin).splitlines()
    cases = {}
    for r in csv.DictReader(line.decode("ascii") for line in lines
                            if line.startswith(b"window,") or b",2025-10-08T18:00Z,ZEC," in line):
        assert (r["window"], r["decision"], r["symbol"]) == ("full", _clock(D), "ZEC")
        key = r["feed"], int(r["micro"])
        assert key not in cases and r["entry"] == _clock(D + H)
        cases[key] = r
    assert set(cases) == {(f, m) for f in FEEDS for m in (0, 200)}
    ends = {f: cases[f, 0]["exit"] for f in FEEDS}
    assert all(cases[f, 200]["exit"] == ends[f] for f in FEEDS)
    tapes = []
    for name in ("recovery/Hours.csv", "critic/Hours.csv"):
        assert frozen["local"][name] == release["files"][name]
        tapes.append(_hours(_pinned(STUDY / name, frozen["local"][name]), ends))
    assert tapes[0] == tapes[1]
    rows = []
    charge, adverse = F(1, 1000), F(1, 1000)
    for (feed, micro), r in cases.items():
        tape = tapes[0][feed]
        cap, extra = F(r["cap"]), F(micro, 10**6)
        assert cap == F(".62")
        opening = tape[r["entry"]][0]
        for ref in (tape[_clock(D - H)][2], opening):
            buy = ceil(ref * (1 + adverse) / tick) * tick
            units = floor((cap - extra) / (step * buy * (1 + charge))) * step
            assert units * buy >= F(".42") and F(rule["minimum"]) <= units <= F(rule["maximum"])
            stress = floor(buy * F(".85") * (1 - adverse) / tick) * tick
            assert units * stress >= max(F(rule["quote_min"]), F(rule["min_funds"]))
        assert (buy, units) == (F(r["buy"]), F(r["units"]))
        trigger = buy * F(".85")
        for i in range(73):
            hour = _clock(D + (i + 1) * H)
            op, low, _ = tape[hour]
            if i == 72 or low <= trigger:
                reason = "time" if i == 72 else "stop"
                basis = op if i == 72 else min(op, trigger)
                assert hour == r["exit"] and reason == r["reason"]
                break
        sell = floor(basis * (1 - adverse) / tick) * tick
        assert sell == F(r["sell"])
        commission_buy, commission_sale = units * buy * charge, units * sell * charge
        debit = units * buy + commission_buy + extra
        credit = units * sell - commission_sale - extra
        gross = units * (basis - opening)
        adjustment = units * adverse * (opening + basis)
        buy_rounding = buy - opening * (1 + adverse)
        sale_rounding = basis * (1 - adverse) - sell
        assert 0 <= buy_rounding < tick and 0 <= sale_rounding < tick
        rounding = units * (buy_rounding + sale_rounding)
        assert adjustment + rounding == units * (buy - opening + basis - sell)
        net = gross - adjustment - rounding - commission_buy - commission_sale - 2 * extra
        assert net == credit - debit and debit <= cap < debit + step * buy * (1 + charge)
        assert (gross, net, debit, credit) == tuple(F(r[k]) for k in ("gross", "net", "debit", "credit"))
        rows.append(dict(feed=feed, extra_micro_per_side=micro, reason=reason, opening=_text(opening),
                         basis=_text(basis), units=_text(units), gross=_text(gross), net=_text(net),
                         adverse=_text(adjustment), tick_rounding=_text(rounding), buy_commission=_text(commission_buy),
                         sale_commission=_text(commission_sale)))
    return dict(rows_checked=len(rows), both_hourly_sources_agree=True, rows=rows)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
