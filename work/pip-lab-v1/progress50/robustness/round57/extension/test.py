import json
from pathlib import Path
import runpy


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
start, boundary = m["BOUNDS"][:2]
hour, stamp, verify = m["HOUR"], m["stamp"], m["verify"]
clock = [start + n * 6 * hour for n in range(1948)]


def sale(t, length=24, reason="time", lag=1):
    return dict(decision=stamp(t), entry=stamp(t + lag * hour), exit=stamp(t + (lag + length) * hour),
                reason=reason, symbol="ETH", debit=".50")


def fixture(t):
    return [dict(decision=stamp(d), symbol="ETH" if d == t else "",
                 status="bought" if d == t else "blank") for d in clock]


def run():
    t = boundary - 6 * hour
    rows = fixture(t)
    rows[clock.index(boundary)].update(symbol="ETH", status="busy")
    stop = sale(t, 5, "stop")
    a = verify("daily", rows, [stop], [])
    assert a["A"]["held_out"] == a["B"]["held_in"] == 1
    assert a["A"]["sold"] == 0 and a["B"]["sold"] == 1 and a["C"]["nominations"] == 0
    delayed = verify("r51", rows, [sale(t, lag=2)], [])
    assert delayed["A"]["buy_decisions"] == 1 and delayed["B"]["sold"] == 1
    assessment = dict(decision=stamp(t), symbol="ETH", status="request", estimate=".49")
    early = verify("r35", rows, [sale(t, 7, "early")], [assessment])
    assert early["B"]["held_in"] == 1
    renewal = dict(decision=stamp(t), symbol="ETH", review=stamp(t + 24 * hour),
                   fresh="ETH", status="extended")
    repeated = fixture(t)
    repeated[clock.index(t + 18 * hour)].update(symbol="ETH", status="busy")
    assert verify("r43", repeated, [sale(t, 48)], [renewal])["B"]["sold"] == 1
    weekly = fixture(t)
    weekly[clock.index(t + 30 * hour)].update(symbol="ETH", status="budget")
    assert verify("r25", weekly, [sale(t)], [])["B"]["statuses"]["budget"] == 1
    invalid = [("daily", rows[:-1], [stop], []), ("daily", rows, [], []),
               ("daily", rows, [stop, stop], []), ("r51", rows, [sale(t)], []),
               ("r35", rows, [sale(t)], [assessment]),
               ("r43", repeated, [sale(t, 48)], [dict(renewal, status="open")]),
               ("r43", repeated, [sale(t, 48)], [dict(renewal, fresh="BTC")]),
               ("r43", repeated, [sale(t, 48)], []), ("r25", weekly, [sale(t, 48)], [])]
    for k, changes in ((0, dict(decision=rows[1]["decision"])), (1, dict(status="missing")),
                       (clock.index(boundary), dict(status="bought"))):
        bad = rows.copy()
        bad[k] = dict(rows[k], **changes)
        invalid.append(("daily", bad, [stop], []))
    for args in invalid:
        try:
            verify(*args)
        except ValueError:
            continue
        raise AssertionError("malformed evidence accepted")
    print("Five synthetic rule paths checked,", len(invalid), "invalid calendars rejected")
    cases = {k: g["Sales.csv"] for rule in m["RULES"] for k, g in m["archive"](rule).items()}
    records = m["analyze"](cases)
    json.dumps(records, allow_nan=False)
    assert len(records) == 52
    for key, items in cases.items():
        groups = records["|".join(key)]
        assert [r["reviews"] for r in groups.values()] == [488, 484, 488, 488]
        assert sum(r["buy_decisions"] for r in groups.values()) == len(items)
        assert sum(r["sold"] for r in groups.values()) == len(items)
        assert all(r["nominations"] + r["blanks"] == r["reviews"] for r in groups.values())
    print("All 52 archived calendars and 208 block counts reconciled")


if __name__ == "__main__":
    run()
