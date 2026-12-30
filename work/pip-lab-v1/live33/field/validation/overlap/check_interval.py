"""Paired sanitized receipt and whole-second crossing tests."""
from decimal import Decimal as D
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
load = runpy.run_path(str(HERE / "verify.py"))["load"]
api = runpy.run_path(str(HERE / "interval.py"))
checked_window, at_check = api["checked_window"], api["at_check"]


def verify():
    h = load("loopback/17742.json", "2aa921d51dd8add5020c200d77c66cf7762348275e649e61aceb2e51343d7b0d")
    s = load("screens/17742.json", "be9c1b0024f386f9ee5cd7666bfbb8412f623034fe31725651f50d66e9f5d324")
    m, c = h["monitor"], s["counts"]
    assert h["cycle"] == s["cycle"] == m["cycle"] == 17742
    assert h["at"] == m["at"] == s["at"]
    assert h["candidates"] == c["candidates"] == 3 and h["workers"] == c["workers"] == 12
    assert m["requested"] == c["requested"] == m["failed"] == s["failed"] == 1
    assert m["complete"] == c["complete"] == m["fresh_until"] == c["fresh_until_ms"] == 0
    assert m["skipped"] == s["skipped"] == 2
    assert h["recent"] is s["quote_health"] is False and h["state"] == s["state"] == "failed"
    lo, hi, closed = checked_window(h["before"], h["checked_at"], h["after"], h["at"])
    assert closed and lo == h["before"] and hi == h["after"]
    assert lo - h["at"] == D("8.3193102") and hi - h["at"] == D("8.3388944")
    assert (hi - lo) * 1000 == D("19.5842") and c["now_ms"] < lo * 1000
    a = checked_window(100.9, 100, 101.1)
    b = checked_window(100.9, 101, 101.1)
    assert a == (D("100.9"), 101, False) and b == (101, D("101.1"), True)
    assert checked_window(100.9, 101, 101) == (101, 101, True)
    assert checked_window(None, 100, None) == (100, 101, False)
    assert checked_window(100.9, None, 101.1) == (D("100.9"), D("101.1"), True)
    assert checked_window(100.9) is None and at_check(None, 101) == "unknown"
    assert at_check(a, 101) == "fresh" and at_check(b, 101) == "ambiguous"
    assert at_check(b, 100.99) == "expired" and at_check(b, 101.1) == "fresh"
    for sample in ((101, 100, 101.1), (100, 101, 100.9), (101, 101, 100), (100, True, 101)):
        try:
            checked_window(*sample)
        except ValueError:
            continue
        raise AssertionError(sample)
    return {"cycle": h["cycle"], "width_ms": str((hi-lo)*1000), "state": h["state"]}


if __name__ == "__main__":
    print(verify())
