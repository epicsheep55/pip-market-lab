"""PIP-434: one frozen KuCoin decision, with no low read at expiry."""
import csv
import io
import json
from datetime import datetime, timedelta
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext
from hashlib import sha256
from pathlib import Path


def pinned(path, expected):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == expected, path.name
    return data.decode("utf-8")


def check():
    base = Path(__file__).resolve().parents[3] / "ideas/round59"
    release = json.loads(pinned(base / "Release.json",
        "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3"))

    def read(name):
        return pinned(base / name, release["files"][name])

    freeze = json.loads(read("Freeze.json"))
    assert "before using that hour" in read("Plan.md")
    terms = "teams/quantity_hold/Rules.json"
    rule = json.loads(pinned(base.parents[2] / terms, freeze["inputs"][terms]))["ZEC"]
    r = {k: D(v) for k, v in rule.items()}
    tick, step = r["tick"], r["step"]
    assert tick == D(".001") and step == D(".0001")
    assert freeze["normal_hold_hours"] == 72 and freeze["extra_per_side"] == [0, 200]
    cap = D(str(freeze["cap"]))
    assert cap == D(".62") and D(str(freeze["minimum"])) == D(".42")
    decision = datetime.fromisoformat("2025-10-08T18:00Z")
    times = [(decision + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
             for h in range(-1, 74)]

    def rows(name):
        return (v for v in csv.DictReader(io.StringIO(read(name)))
                if (v["feed"], v["symbol"]) == ("kucoin", "ZEC"))

    bars = [v for v in rows("critic/Hours.csv") if times[0] <= v["hour"] <= times[-1]]
    assert [v["hour"] for v in bars] == times
    stored = [v for v in rows("Sales.csv") if (v["window"], v["decision"]) == ("full", times[1])]
    assert sorted(v["micro"] for v in stored) == ["0", "200"]
    prior, opening, expiry = D(bars[0]["close"]), D(bars[2]["open"]), D(bars[-1]["open"])
    held = [(v["hour"], D(v["open"]), D(v["low"]), D(v["close"])) for v in bars[2:-1]]
    assert len(held) == 72 and prior > 0 and expiry > 0
    assert all(0 < low <= min(o, c) for _, o, low, c in held)
    up, down, stop = D("1.001"), D(".999"), D(".85")

    def adjusted(price, buy=False):
        multiple = price * (up if buy else down) / tick
        return multiple.to_integral_value(rounding=ROUND_CEILING if buy else ROUND_FLOOR) * tick

    def validate(qty, px):
        assert r["minimum"] <= qty <= r["maximum"] and qty % step == 0
        assert max(r["quote_min"], r["min_funds"]) <= qty * px <= r["quote_max"]

    def lot(px, extra):
        q = step * ((cap - extra) // (step * px * up))
        debit = q * px * up + extra
        assert D(".42") <= q * px < debit <= cap < debit + step * px * up
        validate(q, px)
        validate(q, adjusted(px * stop))
        return q, debit

    with localcontext() as ctx:
        ctx.prec = 48
        test_price, buy, sell = adjusted(prior, True), adjusted(opening, True), adjusted(expiry)
        trigger = buy * stop
        nearest = min(v[2] for v in held)
        (closest,) = [v for v in held if v[2] == nearest]
        hour, op, low, _ = closest
        assert hour == "2025-10-10T21:00Z" and op > low > trigger
        assert not any(l <= trigger for _, _, l, _ in held)
        assert min(op, trigger) == trigger  # hypothetical gap rule only, no touch
        margin = nearest - trigger
        fees = {}
        for sale in stored:
            key = sale["micro"]
            extra = D(key) / 1_000_000
            pre, _ = lot(test_price, extra)
            q, debit = lot(buy, extra)
            for _, _, _, close in held:
                validate(q, adjusted(close))
            validate(q, sell)
            credit = q * sell * down - extra
            fields = dict(cap=cap, units=q, buy=buy, sell=sell, debit=debit,
                          credit=credit, net=credit-debit, gross=q*(expiry-opening))
            assert (sale["entry"], sale["exit"], sale["reason"]) == (times[2], times[-1], "time")
            assert all(D(sale[k]) == v for k, v in fields.items())
            fees[key] = dict(prior_units=str(pre), **{k: str(fields[k])
                             for k in ("units", "debit", "credit", "net", "gross")})
        return dict(feed="kucoin", decision=times[1], prior_close=str(prior),
                    prior_adjusted=str(test_price), entry=times[2], opening=str(opening),
                    buy=str(buy), trigger=str(trigger), lows=len(held), touches=0,
                    nearest=hour, nearest_open=str(op), low=str(low), tick=str(tick),
                    margin=str(margin), margin_ticks=str(margin/tick),
                    expiry=times[-1], expiry_open=str(expiry), sell=str(sell), fees=fees)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
