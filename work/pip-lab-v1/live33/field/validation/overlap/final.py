"""Check 12 closed screen receipts and four published loopback comparisons only."""
from decimal import Decimal as D
from hashlib import sha256
from json import loads
from math import ceil, floor, inf, nextafter
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "operator"
bracket = runpy.run_path(str(HERE / "expiry.py"))["bracket"]
checked_window = runpy.run_path(str(HERE / "interval.py"))["checked_window"]
SERIES = range(17738, 17750)
PAIRS = (17742, 17743, 17744, 17747)
PIN = "b7919a2bfe16024da56383d973973065b3ea4b622669bee80e6490e20e2654fa"


def screen_window(ms):
    """Find the first and last binary64 times whose rounded product ceilings equal ms."""
    if type(ms) is not int or not 0 < ms < 2**53:
        raise ValueError("Invalid millisecond clock")
    times = [t for x in ((ms-1)/1000, ms/1000)
             for t in (nextafter(x, -inf), x, nextafter(x, inf)) if ceil(t*1000) == ms]
    low, high = min(times), max(times)
    if not (ceil(nextafter(low, -inf)*1000) < ms < ceil(nextafter(high, inf)*1000)):
        raise ValueError("Observation interval not bounded")
    return low, high


def verify():
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    digest = sha256()

    def receipt(folder, n):
        name = f"{folder}/{n}.json"
        data = (DATA / name).read_bytes()
        digest.update(name.encode() + b"\0" + data)
        record = loads(data, parse_float=D)
        assert record["cycle"] == n
        return record

    screens = {n: receipt("screens", n) for n in SERIES}
    pairs = {n: receipt("loopback", n) for n in PAIRS}
    assert digest.hexdigest() == PIN
    ages, checked, crossed = {}, {}, []
    totals = [0, 0, 0]
    for n, s in screens.items():
        c = s["counts"]
        published = float(s["at"])
        low, high = screen_window(c["now_ms"])
        assert published <= low <= high
        if n < SERIES[-1]:
            assert high < float(screens[n+1]["at"])
        ages[n] = tuple(round((v-published)*1000, 7) for v in (low, high))
        assert c["holds"] == 0 and s["projected"] is True
        assert c["requested"] + s["skipped"] == c["candidates"]
        assert s["failed"] == c["requested"] and c["complete"] == c["fresh_until_ms"] == 0
        assert s["row_counts"].get("fresh_rows", 0) == 0
        assert bracket(c["complete"], c["now_ms"], c["fresh_until_ms"]) == ("no_pair", "no_pair")
        assert s["quote_health"] is False and s["technical_pass"] is False
        totals = [a+b for a, b in zip(totals, (c["candidates"], c["requested"], s["skipped"]))]
        if n not in pairs:
            continue
        h = pairs[n]
        m = h["monitor"]
        assert n == m["cycle"] and s["at"] == h["at"] == m["at"]
        assert (h["candidates"], h["workers"]) == (c["candidates"], c["workers"])
        assert m["requested"] == c["requested"] and m["skipped"] == s["skipped"]
        assert m["failed"] == s["failed"] and m["complete"] == m["fresh_until"] == 0
        assert h["state"] == s["state"] and h["recent"] is False
        assert D.from_float(high) < h["before"] <= h["after"] < screens[n+1]["at"]
        start, end, closed = checked_window(h["before"], h["checked_at"], h["after"], h["at"])
        assert closed
        checked[n] = tuple(str(x-s["at"]) for x in (start, end))
        if floor(h["before"]) != floor(h["after"]):
            crossed.append(n)
    assert totals == [31, 9, 22] and crossed == [17744]
    assert checked[17744] == ("32.8230948", "32.9479338")
    # An integer from the next second is outside even this real crossing interval.
    h = pairs[17744]
    assert floor(h["before"]) != h["checked_at"]
    try:
        checked_window(h["before"], h["checked_at"]+1, h["after"], h["at"])
    except ValueError:
        pass
    else:
        raise AssertionError("Disjoint shifted second accepted")
    return dict(screens=len(screens), pairs=len(pairs), crossing=crossed,
                screen_age_ms=ages, checked_age_seconds=checked,
                completed_pairs=0, expiry_ambiguities=0, timing_holds=0)


if __name__ == "__main__":
    print(verify())
