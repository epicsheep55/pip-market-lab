"""PIP-434. Independent whole-step sizing for one frozen nomination."""
import csv
import hashlib
import json
from decimal import Decimal as D, localcontext
from pathlib import Path

STUDY = Path(__file__).resolve().parents[3] / "ideas/round59"
FEEDS = ("kucoin", "binance")
CLOSE, REVIEW, OPEN = (f"2025-10-08T{h}:00Z" for h in (17, 18, 19))
PINS = {
    "Freeze.json": "94c1c3eed556b812f1ddedcb4844b971f152ab6e67535d2bc685c36729a73167",
    "Release.json": "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
    "Sales.csv": "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f",
    "Plan.md": "7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89",
}


def _read(path, digest):
    assert path.resolve(strict=True) == path
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest
    return raw


def _select(raw, match):
    lines = iter(raw.decode("utf-8").splitlines())
    header = next(lines).split(",")
    return list(csv.DictReader((s for s in lines if match(s)), fieldnames=header))


def _inputs():
    release = json.loads(_read(STUDY / "Release.json", PINS["Release.json"]))["files"]
    freeze = json.loads(_read(STUDY / "Freeze.json", PINS["Freeze.json"]))
    for name in ("Plan.md", "Sales.csv", "Freeze.json"):
        assert release[name] == PINS[name]
    _read(STUDY / "Plan.md", PINS["Plan.md"])
    rule_file = "teams/quantity_hold/Rules.json"
    rule = json.loads(_read(STUDY.parents[2] / rule_file, freeze["inputs"][rule_file]))["ZEC"]
    assert rule["step"] == "0.0001" and rule["tick"] == "0.001"
    copies = []
    starts = tuple(f"{f},ZEC,{h}," for f in FEEDS for h in (CLOSE, OPEN))
    for name in ("recovery/Hours.csv", "critic/Hours.csv"):
        assert freeze["local"][name] == release[name]
        rows = _select(_read(STUDY / name, release[name]), lambda s: s.startswith(starts))
        for feed in FEEDS:
            assert [r["hour"] for r in rows if r["feed"] == feed] == [CLOSE, OPEN]
        copies.append({(r["feed"], r["hour"]): r for r in rows})
    assert copies[0] == copies[1]
    sales = _select(_read(STUDY / "Sales.csv", PINS["Sales.csv"]),
                    lambda s: f",{REVIEW},ZEC," in s)
    assert len(sales) == 4
    assert {(r["feed"], r["micro"]) for r in sales} == {
        (f, m) for f in FEEDS for m in ("0", "200")}
    return copies[0], sales, {k: D(v) for k, v in rule.items()}


def _size(raw, fee, cap, rule):
    tick, step = rule["tick"], rule["step"]
    up = D("1.001")
    bumped = D(raw) * up
    buy = (bumped // tick + int(bumped % tick != 0)) * tick
    stress = ((buy * D(".85") * D(".999")) // tick) * tick
    assert buy - tick < bumped <= buy and stress > 0
    # Independently enumerate whole steps until the first unaffordable debit.
    def debit(q):
        return q * buy * up + fee

    q = D(0)
    while debit(q + step) <= cap:
        q += step
    assert q * buy >= D(".42") and debit(q) <= cap < debit(q + step)
    margins = {}
    for units in map(D, (".0034", ".0035", ".0036")):
        assert rule["minimum"] <= units <= rule["maximum"] and units % step == 0
        for px in (buy, stress):
            assert max(rule["min_funds"], rule["quote_min"]) <= units * px <= rule["quote_max"]
        assert units * buy >= D(".42")
        margins[str(units)] = format(cap - debit(units), "f")
    assert D(margins[str(q)]) >= 0 > D(margins[str(q + step)])
    return {"units": str(q), "debit": str(debit(q)), "buy": str(buy),
            "stress": str(stress), "slack_usd": margins}


def check():
    assert __debug__
    hours, sales, rule = _inputs()
    result = {}
    with localcontext() as ctx:
        ctx.prec = 60
        for sale in sales:
            f, m = sale["feed"], sale["micro"]
            assert (sale["window"], sale["decision"], sale["symbol"], sale["entry"]) == (
                "full", REVIEW, "ZEC", OPEN)
            assert D(sale["credit"]) - D(sale["debit"]) == D(sale["net"])
            # Infer the pre-trade balance only from this row's settled cash and net.
            cash = D(sale["settled"]) - D(sale["net"])
            cap = min(D(".62"), cash / 10)
            assert cap == D(sale["cap"]) == D(".62")
            fee = D(m) / 1_000_000
            close = _size(hours[f, CLOSE]["close"], fee, cap, rule)
            entry = _size(hours[f, OPEN]["open"], fee, cap, rule)
            assert close["units"] == "0.0034"
            assert entry["units"] == ("0.0035" if m == "0" else "0.0034")
            for field in ("units", "buy", "debit"):
                assert D(entry[field]) == D(sale[field])
            result[f"{f}_{m}"] = {"close": close, "open": entry}
    return {"cap_usd": "0.62", "step": str(rule["step"]), "rows": result}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
