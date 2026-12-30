import runpy
import json
from pathlib import Path


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
case = ("r35", "restart", "kucoin", "0")
clock = m["CALENDARS"]["restart"]
check = m["verify"]


def purchase(i, hours, reason):
    t, when = clock[i]
    return dict(window="restart", feed="kucoin", micro="0", symbol="SOL", decision=when,
                entry=m["stamp"](t + m["HOUR"]), exit=m["stamp"](t + (hours + 1) * m["HOUR"]),
                reason=reason)


def run():
    reviews = [dict(decision=when, symbol="", status="blank") for _, when in clock]
    for i, status in ((0, "bought"), (1, "busy"), (2, "bought"), (3, "busy"),
                      (123, "bought"), (124, "busy"), (483, "bought"), (487, "busy")):
        reviews[i].update(symbol="SOL", status=status)
    sales = [purchase(0, 5, "stop"), purchase(2, 7, "early"),
             purchase(123, 24, "time"), purchase(483, 24, "time")]
    report = check(case, reviews, sales)
    assert report["months"] == {"2026-08": 124, "2026-09": 120, "2026-10": 124, "2026-11": 120}
    assert report["purchases"] == 4 and not report["partial"] and not report["missing"]
    assert report["statuses"]["busy"] == 4
    json.dumps(report)
    blank = [dict(decision=when, symbol="", status="blank") for _, when in m["CALENDARS"]["full"]]
    full = check(("r25", "full", "kucoin", "0"), blank, [])
    assert full["months"]["2026-02"] == 112 and len(full["months"]) == 16
    assert full["purchases"] == 0 and full["reviews"] == 1948
    invalid = [(reviews[1:], sales), (reviews[:-1], sales),
               (reviews[:124] + reviews[244:], sales), (reviews + reviews[:1], sales),
               (reviews[:2][::-1] + reviews[2:], sales), (reviews, sales[1:]),
               (reviews, sales + sales[-1:]), (reviews, sales[::-1])]
    for i, changes in ((1, dict(status="bought")), (1, dict(status="close")),
                       (4, dict(status="busy")), (125, dict(status="missing")),
                       (2, dict(symbol="BTC")), (7, dict(decision=reviews[8]["decision"])),
                       (44, dict(decision="2026-08-12T00:30Z"))):
        altered = reviews.copy()
        altered[i] = dict(reviews[i], **changes)
        invalid.append((altered, sales))
    for i, changes in ((1, dict(exit=reviews[4]["decision"])), (0, dict(reason="time")),
                       (0, dict(entry=reviews[1]["decision"])), (3, dict(exit="2026-12-01T00:00Z"))):
        changed = sales.copy()
        changed[i] = dict(sales[i], **changes)
        invalid.append((reviews, changed))
    for observed, trades in invalid:
        try:
            check(case, observed, trades)
        except ValueError:
            continue
        raise AssertionError("invalid calendar accepted")
    print("Full empty calendar and restart with crossing sales verified")
    print(len(invalid), "incomplete or inconsistent inputs rejected")


if __name__ == "__main__":
    run()
