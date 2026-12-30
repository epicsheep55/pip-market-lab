import json
import runpy
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path


module = runpy.run_path(str(Path(__file__).with_name("module.py")))
summarize = module["summarize"]
key = ("full", "kucoin", "0")
start = datetime(2025, 8, 1)


def stamp(h):
    return (start + timedelta(hours=h)).isoformat(timespec="minutes") + "Z"


def fixture(decision=0, stop=None, gap=False):
    entry = decision + 1
    marks = {}
    for h in (1, 4, 12, 24):
        hit = stop is not None and stop < h
        # If a gap occurs at the scheduled label, the opening sale still has priority.
        raw = "80" if gap and stop <= h else "85" if hit else "100"
        credit = ".399" if raw == "80" else ".424" if hit else ".499"
        marks[h] = dict(exit=stamp(entry + (stop if hit else h)),
                        reason="stop" if hit else "time", raw_exit=raw,
                        sell=str(D(raw) - D(".1")), credit=credit,
                        net=str(D(credit) - D(".5005")), gross=str((D(raw) - 100) / 200),
                        gap=str(int(hit and gap)))
    return dict(window="full", signal="kucoin", execution="kucoin", mode="daily", micro="0",
                decision=stamp(decision), entry=stamp(entry), debit=".5005", buy="100",
                marks=marks, **marks[24])


def tests():
    original = [fixture(), fixture(30, 0), fixture(36, 4, True)]
    summary = summarize(key, original)
    json.dumps(summary, allow_nan=False)
    for h, hours, stops, gaps in [(1, 2, 1, 0), (4, 8, 1, 0), (12, 16, 2, 1), (24, 28, 2, 1)]:
        item = summary[str(h)]
        assert item["stops"] == stops and item["gaps"] == gaps
        assert item["hours"] == hours and item["entry_hour_stops"] == 1
        assert D(item["debit_hours"]) == D(".5005") * hours
    assert summary["4"]["stop_hours"] == {"0": 1}
    assert summary["12"]["stop_hours"] == {"0": 1, "4": 1}
    invalid = [[fixture(0, 5), fixture(6)], [fixture(), fixture(6)], []]
    for h, field, value in (
        (4, "gap", "1"), (4, "reason", "stop"), (12, "reason", "time"),
        (12, "raw_exit", "81"), (12, "gap", "0"), (12, "sell", "79.8"),
        (24, "net", "-0.2"), (1, "credit", "NaN"), (1, "exit", stamp(5)),
    ):
        broken = deepcopy(original)
        broken[2]["marks"][h][field] = value
        invalid.append(broken)
    missing = fixture()
    del missing["marks"][1]
    invalid.append([missing])
    for rows in invalid:
        try:
            summarize(key, rows)
        except ValueError:
            continue
        raise AssertionError("invalid cohort accepted")
    print("4 horizons checked,", len(invalid), "invalid cohorts rejected")


if __name__ == "__main__":
    tests()
