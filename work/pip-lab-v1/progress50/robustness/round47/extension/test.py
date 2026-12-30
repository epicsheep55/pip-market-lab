import json
from pathlib import Path
import runpy


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
key = ("r43", "full", "kucoin", "0")
verify, hour, stamp = m["verify"], m["HOUR"], m["stamp"]
start, boundary, _, _, end = m["BOUNDARIES"]


def sale(t, reason, duration):
    return dict(window="full", feed="kucoin", micro="0", decision=stamp(t), symbol="ETH",
                entry=stamp(t + hour), exit=stamp(t + (1 + duration) * hour), reason=reason)


def run():
    clock = [start + i * 6 * hour for i in range(1948)]
    rows = [dict(decision=stamp(t), symbol="", status="blank") for t in clock]
    i = clock.index(boundary)
    for k, status in ((i-1, "bought"), (i, "busy"), (i+1, "bought"), (i+9, "busy"),
                      (i+10, "bought"), (1944, "late")):
        rows[k].update(symbol="ETH", status=status)
    sales = [sale(clock[i-1], "stop", 5), sale(clock[i+1], "time", 48),
             sale(clock[i+10], "time", 24)]
    report = verify(key, rows, sales)
    json.dumps(report, allow_nan=False)
    assert [r["days"] for r in report.values()] == [122, 121, 122, 122]
    assert report["A"]["held_out"] == report["B"]["held_in"] == 1
    assert report["A"]["unpaid_out"] == 0
    assert report["C"]["bought"] == 0 and report["D"]["statuses"]["late"] == 1
    assert m["boundary"]((boundary - hour, boundary, boundary + hour), boundary) == (1, 0)
    assert m["boundary"]((boundary, boundary + hour, boundary + 2 * hour), boundary) == (0, 0)
    bad = [(rows[1:], sales), (rows[:-1], sales), (rows + rows[:1], sales),
           (rows[:i] + rows[i+484:], sales), (rows, sales[1:]), (rows, sales + sales[:1]),
           (rows, sales[::-1]), (rows, [dict(sales[0], entry=stamp(boundary))] + sales[1:]),
           (rows, sales[:-1] + [dict(sales[-1], exit=stamp(end))])]
    for idx, field, value in ((i, "status", "bought"), (i, "status", "close"),
                              (i+9, "status", "bought"), (i+1, "symbol", "BTC"),
                              (0, "status", "missing"), (2, "decision", stamp(clock[1]))):
        wrong = rows.copy()
        wrong[idx] = dict(rows[idx], **{field: value})
        bad.append((wrong, sales))
    for reviews, trades in bad:
        try:
            verify(key, reviews, trades)
        except ValueError:
            continue
        raise AssertionError("invalid calendar accepted")
    print("Boundary, commitment, expiry and empty-block cases passed")
    print(len(bad), "invalid schedules rejected")


if __name__ == "__main__":
    run()
