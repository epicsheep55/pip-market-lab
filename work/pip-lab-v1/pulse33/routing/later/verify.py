"""PIP-606 independent replay. Only the two pinned-path CSV inputs are read."""
import csv
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_EVEN, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
import json
from math import floor, isfinite
from pathlib import Path
from random import Random
import re
from statistics import mean
from typing import NamedTuple


SOURCE = Path(__file__).resolve().parents[2] / "operator" / "later"
BEGIN, FIRST, END = date(2026, 10, 23), date(2026, 12, 21), date(2026, 12, 30)
HALVES = {date(2026, 11, 27), date(2026, 12, 24)}
CLOSED = {date(2026, 11, 26), date(2026, 12, 25)}
# For this fixed date range the Nov 1 US offset change is on a Sunday.
SCHEDULE = {d: 42 if d in HALVES else 78
            for i in range((END-BEGIN).days+1) if (d := BEGIN+timedelta(days=i)).weekday() < 5
            and d not in CLOSED}
LAST_ENTRY, LAST_EXIT = 75, 76   # five-minute slots from 09:30, indexed from zero
CENT = Decimal(".01")


class Hold(ValueError):
    """Chronology, eligibility or data integrity prevent an observation."""


class Bar(NamedTuple):
    o: Decimal
    h: Decimal
    l: Decimal
    c: Decimal
    volume: int


def et(slot):
    """Local bar start. Pass slot+1 for bar end."""
    h, m = divmod(570 + 5*slot, 60)
    return f"{h:02d}:{m:02d}"


def records(raw, header):
    rows = csv.reader(StringIO(raw.decode("utf-8-sig")), strict=True)
    fields = header.split(",")
    if next(rows, []) != fields:
        raise Hold("header")
    for row in rows:
        if len(row) != len(fields):
            raise Hold("row width")
        yield row


def read(calendar, bars):
    dates = set()
    for stamp, start, end in records(calendar, "Date,Open,Close"):
        d = date.fromisoformat(stamp)
        if BEGIN <= d <= END:
            if (d in dates or d not in SCHEDULE or start != "09:30"
                    or end != et(SCHEDULE[d])):
                raise Hold("ambiguous or unexpected session " + str(d))
            dates.add(d)
    if dates != set(SCHEDULE):
        raise Hold("missing calendar dates " + str(sorted(SCHEDULE.keys()-dates)))
    days = {d: {} for d in SCHEDULE}
    for stamp, *values, volume in records(bars, "Timestamp,Open,High,Low,Close,Volume"):
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:00(?:\.0+)?(?:Z|\+00:00)", stamp):
            raise Hold("invalid UTC bar start")
        utc = datetime.fromisoformat(stamp)
        d = utc.date()
        minutes = (utc.hour-(4 if d < date(2026, 11, 1) else 5))*60 + utc.minute
        slot, rem = divmod(minutes-570, 5)
        if rem or not 0 <= slot < SCHEDULE.get(d, 0) or slot in days[d]:
            raise Hold("unexpected or duplicate bar " + stamp)
        if not re.fullmatch("[0-9]+", volume) or not all(
                re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) for value in values):
            raise Hold("missing or invalid price or volume")
        b = Bar(*map(Decimal, values), int(volume))
        if not (0 < b.l <= b.o <= b.h and b.l <= b.c <= b.h and isfinite(float(b.h))):
            raise Hold("invalid OHLC")
        days[d][slot] = b
    return days


def breakout(d, rows, through):
    """Walk the required prefix only. A gap before selection precludes a later choice."""
    for k in range(through+1):
        if k not in rows:
            raise Hold(f"incomplete decision prefix {d} {et(k)}")
        if k == 2:
            high = max(rows[j].h for j in range(3))
            low = min(rows[j].l for j in range(3))
        if k < 3 or float(rows[k].c) <= float(high):
            continue
        raw = rows[k].c
        entry = round(float(raw), 2)
        mid = (float(high)+float(low))/2
        stop = floor(round(mid*100, 4))/100
        target = round(entry+(entry-stop), 2)
        return {"date": str(d), "slot": k, "start_et": et(k), "close_et": et(k+1),
                "or_high": str(high), "or_low": str(low), "raw_entry": str(raw),
                "entry": entry, "stop": stop, "target": target,
                "midpoint_decimal": str((high+low)/2),
                "decimal_stop_floor": float(((high+low)/2).quantize(CENT, rounding=ROUND_FLOOR)),
                "half_cent": raw % CENT == Decimal(".005"),
                "decimal_half_even": float(raw.quantize(CENT, rounding=ROUND_HALF_EVEN)),
                "decimal_half_up": float(raw.quantize(CENT, rounding=ROUND_HALF_UP))}
    return None


def choose(days):
    denied = []
    for d in SCHEDULE:
        if d < FIRST or d in HALVES:
            continue
        choice = breakout(d, days.get(d, {}), LAST_ENTRY)
        if choice is None:
            denied.append(str(d))
            continue
        if not 0 < choice["stop"] < choice["entry"] < choice["target"]:
            raise Hold(f"first breakout has invalid risk {d}")
        past, omitted = {}, []
        for prior, expected in SCHEDULE.items():
            if not 1 <= (d-prior).days <= 59:
                continue
            sample = days.get(prior, {})
            if expected == 78 and set(sample) == set(range(78)):
                past[prior] = tuple(sample[j] for j in range(78))
            else:
                omitted.append({"date": str(prior), "bars": len(sample),
                                "reason": "half day" if expected == 42 else "missing bars"})
        if len(past) < 20:
            raise Hold(f"insufficient pool {len(past)} for {d}, omitted {omitted}")
        choice.update(earlier_no_breakout=denied, prior_from=str(d-timedelta(days=59)),
                      prior_full=len(past), first_full=str(min(past)), last_full=str(max(past)),
                      prior_omissions=omitted)
        return d, choice, past
    raise Hold("no breakout by the last permitted close")


def observe(choice, rows):
    """Barriers touched inside the same bar have unknown order. Use loss first."""
    k, e, s, t = (choice[x] for x in ("slot", "entry", "stop", "target"))
    missing = [et(i) for i in range(k+1, LAST_EXIT+1) if i not in rows]
    status = {"expected_bars": LAST_EXIT-k, "missing_starts_et": missing,
              "cutoff_close": str(rows[LAST_EXIT].c) if LAST_EXIT in rows else None}
    for i in range(k+1, LAST_EXIT+1):
        if i not in rows:
            return dict(status, outcome="unknown", R=None, first_gap_et=et(i))
        b = rows[i]
        stop, target = float(b.l) <= s, float(b.h) >= t
        if stop or target:
            return dict(status, outcome="stop" if stop else "target",
                        R=-1.0 if stop else round((t-e)/(e-s), 2),
                        first_bar_start_et=et(i), first_bar_close_et=et(i+1),
                        first_bar_high=str(b.h), first_bar_low=str(b.l),
                        both_touched=stop and target,
                        opens_beyond_barrier=float(b.o) < s or float(b.o) > t)
    return dict(status, outcome="close", R=round((float(rows[LAST_EXIT].c)-e)/(e-s), 2))


def history(past):
    results = []
    for d, sample in past.items():
        rows = dict(enumerate(sample))
        event = breakout(d, rows, LAST_EXIT)
        if event is None or event["entry"] <= event["stop"]:
            continue
        results.append(event | observe(event, rows))
    def stats(events):
        cnt = Counter(e["outcome"] for e in events)
        return {"triggered": len(events), **{k: cnt[k] for k in ("target", "stop", "close")},
                "green": sum(e["R"] > 0 for e in events),
                "avg_R": round(mean(e["R"] for e in events), 3) if events else None}
    return {"skill": stats(results), "strict_1550": stats([e for e in results if e["slot"] <= LAST_ENTRY]),
            "zero_followup": [e["date"] for e in results if e["slot"] == LAST_EXIT],
            "same_bar_both": [e["date"] for e in results if e.get("both_touched")],
            "rounding_cases": [{k:e[k] for k in ("date","raw_entry","entry","decimal_half_even",
                                                  "decimal_half_up","stop","decimal_stop_floor")}
                               for e in results if e["half_cent"] or e["decimal_stop_floor"] != e["stop"]],
            "trades": [[e["date"], e["close_et"], e["entry"], e["stop"], e["target"],
                        e["outcome"], e["R"]] for e in results]}


def continuations(change, past):
    """Independent aggregate calculation. No access to later prices or skill code."""
    pool = {}
    for j in range(1, 78):
        pool[j] = [tuple(float(v)/float(day[j-1].c) for v in (day[j].l, day[j].h, day[j].c))
                   for day in past.values()]
    k, e, s, t = (change[x] for x in ("slot", "entry", "stop", "target"))
    rng, counts, finals, score = Random(19), Counter(), [], []
    for _ in range(10_000):
        level, result = e, "close"
        for j in range(k+1, LAST_EXIT+1):
            slot = max(1, min(77, j+rng.randint(-2, 2)))
            lo, hi, multiplier = rng.choice(pool[slot])
            if result == "close":
                if level*lo <= s:
                    result = "stop"
                elif level*hi >= t:
                    result = "target"
            # Continue the full sampled path to preserve all draws for the next replay.
            level *= multiplier
        counts[result] += 1
        counts["green"] += result == "target" or result == "close" and level > e
        score.append({"target": round((t-e)/(e-s), 4), "stop": -1.0,
                      "close": (level-e)/(e-s)}[result])
        finals.append(level)
    finals.sort()
    return {**{name: counts[name] for name in ("target", "stop", "close", "green")},
            "avg_R": round(mean(score), 3), "p5_close": round(finals[500], 2),
            "median_close": round(finals[5000], 2), "p95_close": round(finals[9500], 2)}


def audit(calendar, bars):
    days = read(calendar, bars)
    d, choice, past = choose(days)
    k = choice["slot"]
    before = {day: rows for day, rows in days.items() if day < d}
    before[d] = {i: days[d][i] for i in range(k+1)}
    # In-memory falsifier only. Replace all later rows with a two-touch candle.
    fake = Bar(Decimal(str(choice["entry"])), Decimal(str(choice["target"]))+CENT,
               Decimal(str(choice["stop"]))-CENT, Decimal(str(choice["entry"])), 1)
    altered = {day: {i: (b if day < d or day == d and i <= k else fake)
                     for i, b in rows.items()} for day, rows in days.items()}
    simulations, prior = continuations(choice, past), history(past)
    for test in (before, altered):
        date2, choice2, past2 = choose(test)
        if (date2, choice2, past2) != (d, choice, past) or history(past2) != prior or (
                continuations(choice2, past2) != simulations):
            raise Hold("future change altered the pre-trigger analysis")
    return {"sha256": {"calendar.csv": sha256(calendar).hexdigest(), "spy.csv": sha256(bars).hexdigest()},
            "scope": "retrospective SPY IEX five-minute study, no fills",
            "scheduled_dates": len(days), "scheduled_half_days": sorted(map(str, HALVES)),
            "rows": sum(map(len, days.values())),
            "incomplete": {str(day):len(rows) for day, rows in days.items() if len(rows) != SCHEDULE[day]},
            "selection": choice, "history": prior, "simulated_10000": simulations,
            "later": observe(choice, days[d]),
            "checks": {"withheld_and_replaced_future_unchanged": True,
                       "withheld_outcome": observe(choice, before[d])["outcome"],
                       "synthetic_two_touch_outcome": observe(choice, altered[d])["outcome"]}}


if __name__ == "__main__":
    result = audit((SOURCE/"calendar.csv").read_bytes(), (SOURCE/"spy.csv").read_bytes())
    print(json.dumps(result, indent=2, allow_nan=False))
