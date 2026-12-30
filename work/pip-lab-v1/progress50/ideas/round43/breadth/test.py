"""Small synthetic clocks with distinct cache values. No historical access."""
import csv
from io import StringIO


def test(project, write_tape, h):
    total = 0

    def check(valid):
        nonlocal total
        if not valid:
            raise AssertionError(total + 1)
        total += 1

    def schedule(another="", end=60):
        return project({0: "BTC", 18*h: another, 36*h: ""}, end*h)

    def invalid(fn, *args):
        try:
            fn(*args)
        except (ValueError, KeyError):
            return True
        return False

    plain, p = schedule()
    base = {-h} | {t*h for t in range(1, 26)}
    check(plain["BTC"] == base and p["eligible"] == 1)
    check(17*h in plain["BTC"] and 19*h in plain["BTC"])
    check(0 not in plain["BTC"] and 26*h not in plain["BTC"])
    check(schedule("ETH")[0]["BTC"] == base)
    extra, e = schedule("BTC", 50)
    check(extra["BTC"] == {-h} | {i*h for i in range(1, 50)})
    check(e["eligible"] == 2 and e["extended"] == 1 and e["requested"] == 76)
    check(e["unique"] == 50 and e["added_unique"] == 6)
    check(schedule("BTC", 49)[1]["extended"] == 0)
    check(max(schedule("BTC", 49)[0]["BTC"]) == 43*h)
    check(schedule("", 25)[1]["late"] == 1 and schedule("", 25)[1]["unique"] == 0)
    check(schedule("", 26)[1]["eligible"] == 1)
    check(invalid(project, {0: "BTC"}, 60*h))
    check(invalid(project, {0: "OTHER", 18*h: ""}, 60*h))
    blank, b = project({0: ""}, 60*h)
    check(not any(blank.values()) and b["eligible"] == 0)
    merged = dict(blank, BTC={0, h, 2*h})
    cached = {("BTC", h): ("3", "2", "3")}
    needed = [("BTC", t, ("5", "1", "4")) for t in (0, 2*h)]
    out = StringIO()
    args = csv.writer(out, lineterminator="\n"), "kucoin", merged
    def clean(*values):
        return values
    check(write_tape(*args, cached.copy(), needed, clean) == dict(reused=1, extracted=2))
    check(out.getvalue().splitlines()[1] == "kucoin,BTC,1970-01-01T01:00Z,3,2,3")
    for bad in ([], needed[:-1], needed + needed, needed[::-1]):
        check(invalid(write_tape, *args, cached.copy(), bad, clean))
    return total
