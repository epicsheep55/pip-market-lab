"""Independent register and dollar-ledger check. No network or primary-model imports."""

import csv
import hashlib
import json
import sys
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
FEES = {"standard": Q(1, 2000), "higher": Q(1, 500)}
FIRST = Q(40000)
PACE = Q(48000)
YEARS = range(2016, 2026)
BLOCKS = {"early": range(2015, 2018), "middle": range(2018, 2021),
          "recent": range(2021, 2025)}


def check(ok, problem):
    if not ok:
        raise ValueError(problem)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    check(all(None not in r and None not in r.values() for r in rows), path)
    return rows


def keyed(rows, keys):
    out = {tuple(r[k] for k in keys): r for r in rows}
    check(len(rows) == len(out), "Duplicate input identity")
    return out


def stamp(s):
    dt = datetime.fromisoformat(s)
    check(dt.tzinfo is not None and dt.utcoffset() == timedelta(0), s)
    return dt


def year_end(year):
    # None of these final weekdays was an exchange holiday.
    d = date(year, 12, 31)
    return d - timedelta(days=max(0, d.weekday() - 4))


def timing(y, published, observed):
    pub = date.fromisoformat(published)
    early = date(y, 12, 1)
    check(early <= pub <= date(y, 12, 29) and pub < year_end(y), published)
    if observed:
        check(early <= date.fromisoformat(observed) <= pub, observed)


def factors(row):
    """Return low, displayed and high wealth multiples. No cash-exit approximations."""
    mode = row["method"]
    old, new, pct = (row[k] for k in ("start", "end", "percent"))
    if mode == "missing":
        check(not (old or new or pct), "Numeric record on a missing observation")
        return None
    check(row["ticker"] and row["source"], row)
    half = Q(row["precision"]) / 2
    check(half > 0, row)
    if mode == "annual":
        check(not old and not new, row)
        observed = 1 + Q(pct) / 100
        line = (observed - half / 100, observed, observed + half / 100)
    else:
        check(mode in {"graph", "ratio"} and not pct, row)
        a, b = Q(old), Q(new)
        check(min(a, b) > half, row)
        line = ((b - half) / (a + half), b / a, (b + half) / (a - half))
    check(0 < line[0] <= line[1] <= line[2], row)
    return line


def read_register():
    source_hash = {}
    lock = json.loads((BASE / "Freeze.json").read_text(encoding="utf-8-sig"))
    check(lock["plan"].lower() == sha(BASE / "Plan.md"), "Plan differs from lock")
    source_hash["Plan.md"] = sha(BASE / "Plan.md")
    source_hash["Freeze.json"] = sha(BASE / "Freeze.json")
    by_year = {}
    for folder, years in BLOCKS.items():
        directory = BASE / folder
        for f in ["Selections.csv", "SelectionLock.json", "Outcomes.csv"]:
            source_hash[folder + "/" + f] = sha(directory / f)
        seal = json.loads((directory / "SelectionLock.json").read_text(encoding="utf-8-sig"))
        check(seal["sha256"].lower() == sha(directory / "Selections.csv"), folder)
        check(stamp(lock["utc"]) <= stamp(seal["utc"]) <= datetime.now(timezone.utc), folder)
        keys = ["signal_year", "rank"]
        picks = keyed(table(directory / "Selections.csv"), keys)
        facts = keyed(table(directory / "Outcomes.csv"), keys)
        expected = {(str(y), str(i)) for y in years for i in range(1, 6)}
        check(set(picks) == set(facts) == expected, folder)
        for y in years:
            entries = []
            references = set()
            for rank in range(1, 6):
                key = (str(y), str(rank))
                s, o = picks[key], facts[key]
                t = s["ticker"]
                check(t == o["ticker"], key)
                if t:
                    timing(y, s["published"], s["as_of"])
                    check(s["issuer"] and s["basis"] and s["url"] and
                          s["search_pass"] in ("1", "2", "3", "4"), key)
                    references.add((s["url"], s["published"], s["search_pass"]))
                else:
                    check(o["method"] == "missing", key)
                entries.append((t, factors(o)))
            tickers = [t.upper() for t, _ in entries if t]
            check(len(tickers) == len(set(tickers)) and len(tickers) in (0, 5), y)
            check(len(references) == int(bool(tickers)), y)
            by_year[y + 1] = entries
    ix = keyed(table(BASE / "Index.csv"), ["year"])
    source_hash["Index.csv"] = sha(BASE / "Index.csv")
    check(set(ix) == {(str(y),) for y in YEARS}, "Missing index year")
    benchmarks = {}
    for y in YEARS:
        r = ix[(str(y),)]
        check(r["source"] and Q(r["precision"]) > 0, y)
        check(date.fromisoformat(r["start"]) == year_end(y - 1) and
              date.fromisoformat(r["end"]) == year_end(y), y)
        benchmarks[y] = 1 + Q(r["percent"]) / 100
    return by_year, benchmarks, source_hash


def proceeds(budget, multiple, rate):
    """Account for purchase by solving the fee first, then book a sale at marked value."""
    buy_fee = (1 + rate * budget) / (1 + rate)
    invested = budget - buy_fee
    if invested < 25:
        return budget
    check(buy_fee == 1 + invested * rate, "Entry ledger failed")
    gain = invested * (multiple - 1)
    sell_fee = 1 + (invested + gain) * rate
    return budget + gain - buy_fee - sell_fee


def liquidation(start, rows, rate, level=1, omit=""):
    check(len(rows) == 5, "Broken denominator")
    return sum(start / 5 if t == omit else proceeds(start / 5, f[level], rate)
               for t, f in rows)


def reconstruction(register, market, rate, carry):
    output = {}
    prior = None
    length = 0
    for y, rows in sorted(register.items()):
        ok = [(token, fs) for token, fs in rows if fs]
        complete = len(ok) == 5
        if not carry or not complete:
            prior = None
            length = 0
        previous = {k: FIRST for k in ["basket", "index", "without_best", "low", "high"]}
        if prior:
            previous.update(prior)
        result = dict(priced=len(ok), basket=None, without_best=None, low=None, high=None,
                      omitted="", index=None, cash=FIRST, goal=None)
        if not carry or complete:
            result["index"] = proceeds(previous["index"], market[y], rate)
            result["goal"] = FIRST + (length + 1) * PACE
        if complete:
            length += 1
            best = min(rows, key=lambda tf: (-tf[1][1], tf[0]))[0]
            result["omitted"] = best
            for level, name in enumerate(["low", "basket", "high"]):
                result[name] = liquidation(previous[name], rows, rate, level)
            result["without_best"] = liquidation(previous["without_best"], rows, rate, omit=best)
            check(result["low"] <= result["basket"] <= result["high"], y)
            prior = result
        elif not carry:
            partial = sum(proceeds(FIRST / 5, f[1], rate) for _, f in ok)
            result["known"] = partial
            result["needed"] = max(0, FIRST + PACE - partial)
        output[y] = result
    return output


def counts(fresh):
    success = {y: None if v["basket"] is None else v["basket"] >= v["goal"]
               for y, v in fresh.items()}
    pair = [(success[y - 1], success[y]) for y in success if y - 1 in success]
    return {
        "complete": sum(v is not None for v in success.values()),
        "hits": sum(v is True for v in success.values()),
        "observed_pairs": sum(None not in p for p in pair),
        "observed_repeat_hits": sum(p == (True, True) for p in pair),
        "max_repeat_pairs_if_all_unknowns_hit": sum(False not in p for p in pair),
        "pairs_excluded_by_at_least_one_observed_miss": sum(False in p for p in pair),
        "observed_misses_robust_to_display_rounding": sum(
            r["high"] is not None and r["high"] < r["goal"] for r in fresh.values()),
    }


def artificial():
    timing(2017, "2017-12-28", "2017-12-27")
    timing(2018, "2018-12-29", "")
    for args in [(2023, "2023-12-29", ""), (2017, "2017-12-29", ""),
                 (2016, "2016-12-30", ""), (2015, "2015-12-15", "2015-12-16"),
                 (2021, "2021-12-24", "2021-11-30")]:
        try:
            timing(*args)
        except ValueError:
            continue
        raise ValueError("Bad timing accepted")
    check(year_end(2016) == date(2016, 12, 30), "Saturday")
    check(year_end(2023) == date(2023, 12, 29), "Sunday")
    for rate in FEES.values():
        check(proceeds(Q(8), Q(3), rate) == 8, "Small order incorrectly filled")
        flat_expected = (FIRST - 5) * (1 - rate) / (1 + rate) - 5
        check(5 * proceeds(FIRST / 5, Q(1), rate) == flat_expected, "Flat market fee error")
        tied = [(t, (Q(3),) * 3) for t in "ECDAB"]
        hole = tied[:4] + [("B", None)]
        data = {1: tied, 2: tied, 3: hole, 4: tied, 5: hole}
        index = {y: Q(1) for y in data}
        fresh = reconstruction(data, index, rate, False)
        path = reconstruction(data, index, rate, True)
        check(path[1]["omitted"] == "A", "Tie selection")
        check(path[1]["without_best"] == 8000 + 4 * path[1]["basket"] / 5, "Idle fifth")
        check(path[3]["basket"] is None and path[5]["index"] is None, "Gap bridged")
        check(path[4] == path[1] == fresh[2], "Did not reset")
        check(path[2]["goal"] == 136000 and path[2]["basket"] > path[1]["basket"], 2)
        check(fresh[3]["priced"] == 4 and fresh[3]["known"] == 4 * fresh[1]["basket"] / 5, 3)
        check(counts(fresh)["observed_repeat_hits"] == 1, "Incorrect pair count")
    return "Synthetic date, fee, omission, tie, residual, repeat and gap checks passed"


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    print(artificial())
