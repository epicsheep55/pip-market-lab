"""Timestamp-only sensitivity for the independently verified, complete 40-slot input."""

import re


NS = 1_000_000_000
TARGET = {"entry": 17 * 3600 + 38 * 60 + 10, "exit": 17 * 3600 + 53 * 60 + 10}


def _clock(day, stamp):
    match = re.fullmatch(
        r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([0-9]{2}):([0-5][0-9]):([0-5][0-9])"
        r"(?:\.([0-9]{1,9}))?(?:Z|\+00:00)", stamp)
    if not match or match[1] != day:
        raise ValueError("invalid UTC stamp")
    seconds = 3600 * int(match[2]) + 60 * int(match[3]) + int(match[4])
    return seconds * NS + int((match[5] or "").ljust(9, "0"))


def timing(rows):
    """Apply after check.coverage. No older record can replace a selection."""
    dates = {}
    ages = []
    for row in rows:
        day, side = row["day"], row["slot"]
        times = dates.setdefault(day, {})
        if side not in TARGET or side in times or row["status"] != "present" or not row["data"]:
            raise ValueError("unexpected or missing selection")
        times[side] = _clock(day, row["data"][0]["t"])
        age = TARGET[side] * NS - times[side]
        if not 0 <= age <= 5 * NS:
            raise ValueError("outside original lookback")
        ages.append(age)
    if len(dates) != 20 or len(ages) != 40:
        raise ValueError("full source required")
    elapsed = [t["exit"] - t["entry"] for t in dates.values()]
    paired = sum(all(TARGET[k] * NS - t[k] <= NS for k in TARGET) for t in dates.values())
    return dict(slots=len(ages), pairs=len(dates), min_age_ns=min(ages), max_age_ns=max(ages),
                min_elapsed_ns=min(elapsed), max_elapsed_ns=max(elapsed),
                slots_1s=sum(age <= NS for age in ages), pairs_1s=paired)
