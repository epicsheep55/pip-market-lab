"""PIP-166, a preregistered retrospective comparison of hourly account marks only."""
import csv
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from math import prod
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSV = HERE.parent / "beebots" / "beebots-30-days-hourly.csv"
PIN = "c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308"
PLAN = "2c68fe94b54373419fd2361ba80fb1e10ce0dfec937b0d9532c67bc016887764"
START = datetime(2026, 9, 25, 17, tzinfo=timezone.utc)
END = datetime(2026, 10, 25, 17, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
WEEK = 168 * HOUR
NAMES = ("Breezy", "Bizzy", "Boozy")
SERIES = ("primary", "forced", "thirds", "cash") + NAMES


def require(value, message):
    if not value:
        raise ValueError(message)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%MZ")


def parse(raw):
    reader = csv.reader(io.StringIO(raw.decode("ascii")), strict=True)
    require(next(reader, []) == ["hour_utc", "breezy_usd", "bizzy_usd", "boozy_usd", "total_usd"], "headers")
    marks = {}
    previous = None
    for row in reader:
        require(len(row) == 5, "partial account row")
        time = datetime.strptime(row[0], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
        require(iso(time) == row[0] and time.minute == 0 and (previous is None or time > previous),
                "duplicate or unordered timestamp")
        require(all(re.fullmatch(r"(0|[1-9][0-9]*)(\.[0-9]{1,2})?", x) and D(x) > 0 for x in row[1:]),
                "each mark must be a positive number of whole cents")
        marks[time] = tuple(int(D(x)*100) for x in row[1:4])
        previous = time
    require(bool(marks), "empty series")
    return marks


def gaps(marks, start, finish):
    return [start+k*HOUR for k in range((finish-start)//HOUR+1) if start+k*HOUR not in marks]


def gaps_summary(missing):
    blocks = []
    for hour in missing:
        if not blocks or blocks[-1][1]+HOUR != hour:
            blocks.append([hour, hour])
        else:
            blocks[-1][1] = hour
    return [dict(first_missing=iso(a), last_missing=iso(b), missing_hours=(b-a)//HOUR+1)
            for a, b in blocks]


def ratios(marks, left, right):
    if left not in marks or right not in marks:
        return None
    return tuple(F(end, start) for start, end in zip(marks[left], marks[right], strict=True))


def choose(marks, decision):
    prior = ratios(marks, decision-WEEK, decision)
    if prior is None:
        return prior, None, None
    leader = prior.index(max(prior))
    return prior, NAMES[leader], NAMES[leader] if prior[leader] > 1 else "cash"


def describe(factor):
    if factor is None:
        return None
    dec = D(factor.numerator)/D(factor.denominator)
    return {"factor": str(factor), "percent": f"{(dec-1)*100:.6f}",
            "illustrative_end_usd_from_8": f"{dec*8:.6f}"}


def window(marks, decision):
    start, finish = decision+HOUR, decision+HOUR+WEEK
    # The choice is finalized before the outcome endpoints are consulted.
    prior, leader, primary = choose(marks, decision)
    y = ratios(marks, start, finish)
    observed = dict(zip(NAMES, y if y else [None]*3, strict=True))
    observed["cash"] = F(1)
    observed["thirds"] = sum(y)/3 if y else None
    observed["primary"], observed["forced"] = observed.get(primary), observed.get(leader)
    inputs, outputs = gaps(marks, decision-WEEK, decision), gaps(marks, start, finish)
    next_leader = NAMES[y.index(max(y))] if y else None
    return dict(lookback_utc=iso(decision-WEEK), decision_utc=iso(decision),
                delayed_start_utc=iso(start), finish_utc=iso(finish),
                lookback_missing=len(inputs), measurement_missing=len(outputs),
                missing_endpoint_utc=[iso(t) for t in (decision-WEEK, decision, start, finish) if t not in marks],
                continuous_both_ranges=not inputs and not outputs,
                prior={name:describe(v) for name, v in zip(NAMES, prior, strict=True)} if prior else None,
                leader=leader, primary_choice=primary, next_leader=next_leader,
                retained_first=(leader == next_leader) if leader and next_leader else None,
                outcome={name:describe(observed[name]) for name in SERIES})


def combine(rows, series):
    values = [r["outcome"][series] for r in rows]
    if not values or None in values:
        return None
    return prod((F(x["factor"]) for x in values), start=F(1))


def score(rows):
    endings = {s:combine(rows, s) for s in SERIES}
    a, b = endings["primary"], endings["thirds"]
    beats = a > 1 and a > b if a is not None and b is not None else None
    return dict(weeks=len(rows), primary_strictly_above_cash_and_thirds=beats,
                compound={name:describe(factor) for name, factor in endings.items()})


def aggregate(marks):
    rows = [window(marks, START+week*WEEK) for week in range(1, 4)]
    shared = []
    for row in rows:
        if any(row["outcome"][key] is None for key in ("primary", "forced", "thirds")):
            break
        shared.append(row)
    evaluable = [w["retained_first"] for w in rows if w["retained_first"] is not None]
    strict = [r["decision_utc"] for r in rows if r["continuous_both_ranges"]]
    return dict(weeks=rows, matched_prefix=score(shared), full_schedule=score(rows),
                rank_persistence=dict(first=sum(evaluable), evaluable=len(evaluable),
                                      unknown=len(rows)-len(evaluable)),
                continuous_decisions_utc=strict, final_incomplete_hours=(END-(START+4*WEEK+HOUR))//HOUR)


def tests():
    t = START+WEEK
    a, b = t+HOUR, t+WEEK+HOUR
    fake = {START+i*HOUR:(100, 100, 100) for i in range(2*168+2)}
    fake[t] = (130, 130, 80)
    fake[a] = (200, 110, 150)
    fake[b] = (180, 140, 160)
    cases = {}
    def test(name, ok):
        require(ok, name)
        cases[name] = "ok"
    clean = window(fake, t)
    test("positive_tie_csv_order", clean["primary_choice"] == "Breezy")
    test("delayed_price", clean["outcome"]["primary"]["factor"] == "9/10")
    test("continuity", clean["continuous_both_ranges"])
    test("all_losers", choose(fake | {t:(80, 90, 99)}, t)[1:] == ("Boozy", "cash"))
    test("flat_top_sits_out", choose(fake | {t:(90, 100, 99)}, t)[1:] == ("Bizzy", "cash"))
    altered = {k:((2, 90, 7) if k > t else v) for k, v in fake.items()}
    test("future_invariance", choose(altered, t) == choose(fake, t))
    test("truncated_history", choose({k:v for k,v in fake.items() if k <= t}, t) == choose(fake, t))
    test("disjoint_choice_and_pricing", window(altered, t)["outcome"] != clean["outcome"])
    for name, key in (("ranking_start", START), ("ranking_end", t), ("outcome_start", a), ("outcome_end", b)):
        incomplete = {k:v for k,v in fake.items() if k != key}
        row = window(incomplete, t)
        test(name+"_missing", row["outcome"]["primary"] is None and
             (row["leader"] is None) == (key in (START, t)))
    cash_gap = {k:v for k,v in fake.items() if k != b} | {t:(70, 80, 90)}
    row = window(cash_gap, t)
    test("known_cash_missing_peer", row["outcome"]["primary"]["factor"] == "1" and
         row["outcome"]["thirds"] is None)
    gapped = window({k:v for k,v in fake.items() if k not in (t-HOUR, a+HOUR)}, t)
    test("interior_gap", not gapped["continuous_both_ranges"] and gapped["outcome"] == clean["outcome"]
         and gapped["lookback_missing"] == gapped["measurement_missing"] == 1)
    test("equal_split_of_ratios", F(clean["outcome"]["thirds"]["factor"]) == (F(9,10)+F(14,11)+F(16,15))/3)
    test("missing_not_spliced", combine([clean, row, clean], "thirds") is None)
    header = b"hour_utc,breezy_usd,bizzy_usd,boozy_usd,total_usd\n"
    line = b"2026-09-25T17:00Z,1,1,1,3\n"
    for label, body in (("duplicate", line*2), ("unordered", line+line.replace(b"17:", b"16:")),
                        ("zero", line.replace(b",1,", b",0,")), ("fractional_cent", line.replace(b",1,", b",1.001,")),
                        ("nonhourly", line.replace(b"17:00", b"17:01"))):
        try:
            parse(header+body)
        except ValueError:
            test("reject_"+label, True)
        else:
            raise ValueError(label)
    return cases


def run():
    require(sys.version_info[:2] == (3, 12), "requires Python 3.12")
    require(sha256((HERE/"Plan.md").read_bytes()).hexdigest() == PLAN, "changed protocol")
    checks = tests()
    raw = CSV.read_bytes()
    require(sha256(raw).hexdigest() == PIN, "changed CSV")
    marks = parse(raw)
    require(min(marks) == START and max(marks) == END, "unexpected endpoints")
    missing = gaps(marks, START, END)
    return dict(scope="Previously studied hourly account marks. No executable returns.",
                sha256={"Plan.md":PLAN, "hourly_csv":PIN, "weekly.py":sha256(Path(__file__).read_bytes()).hexdigest()},
                source=dict(observed=len(marks), expected=(END-START)//HOUR+1, missing=len(missing),
                            gaps=gaps_summary(missing)), synthetic=checks, **aggregate(marks))


def save(filename, value):
    path = HERE / filename
    raw = (json.dumps(value, sort_keys=True, indent=2)+"\n").encode()
    if path.is_file():
        require(path.read_bytes() == raw, "refuse conflicting output " + filename)
    else:
        with path.open("xb") as f:
            f.write(raw)
    print(filename, sha256(raw).hexdigest())


if __name__ == "__main__":
    save("Results.json", run())
