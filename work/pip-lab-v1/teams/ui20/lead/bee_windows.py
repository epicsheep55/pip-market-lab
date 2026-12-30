"""Check observed periods above original allocations. No interpolation or per-trade inference."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BEES = HERE.parents[1] / "beebots"
DATA = BEES / "beebots-30-days-hourly.csv"
HOUR = timedelta(hours=1)


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def cents(raw):
    amount = Decimal(raw)*100
    assert int(amount) == amount
    return int(amount)


def price_periods(marks, base):
    runs = []
    for t, amount in marks.items():
        if amount <= base:
            continue
        if not runs or runs[-1][-1] + HOUR != t:
            runs.append([])
        runs[-1].append(t)
    assert sum(map(len, runs)) == sum(amount > base for amount in marks.values())
    for run in runs:
        assert marks.get(run[0]-HOUR, base) <= base and marks.get(run[-1]+HOUR, base) <= base
        assert (run[-1]-run[0])//HOUR + 1 == len(run)
    return runs


def record(marks, base):
    periods = price_periods(marks, base)
    peak = max(marks.values())
    highest = [stamp(t) for t,v in marks.items() if v == peak]
    end = marks[max(marks)]
    longest = max(periods, key=len, default=[])
    above = [t for t,v in marks.items() if v > base]
    # Count a UTC day only with 25 consecutive boundaries including both midnights.
    complete = []
    gains = []
    missing = []
    for t in (min(marks).replace(hour=0) + timedelta(days=i) for i in range(1,30)):
        if not all(t+i*HOUR in marks for i in range(25)):
            missing.append(stamp(t)[:10])
            continue
        complete.append(stamp(t)[:10])
        if marks[t+24*HOUR] > marks[t]:
            gains.append(stamp(t)[:10])
    assert len(complete)+len(missing) == 29
    return {"nominal_cents":base, "first_mark_cents":marks[min(marks)],
            "peak_cents":peak,"peak_utc":highest,"peak_vs_nominal_cents":peak-base,
            "above":len(above),"equal":sum(v==base for v in marks.values()),
            "below":sum(v<base for v in marks.values()),
            "first_above":stamp(above[0]) if above else None,
            "last_above":stamp(above[-1]) if above else None,
            "longest_above":([stamp(longest[0]),stamp(longest[-1]),len(longest)] if longest else None),
            "consecutive_runs_above":[[stamp(r[0]),stamp(r[-1]),len(r)] for r in periods],
            "end_mark_cents":end,"finish_vs_nominal_cents":end-base,
            "change_from_peak_cents":end-peak,
            "complete_midnight_intervals":len(complete), "positive_days_utc":gains,
            "days_missing_marks_utc":missing}


def main():
    if not __debug__:
        raise ValueError("Use Python with assertions enabled.")
    csv_hash = hashlib.sha256(DATA.read_bytes()).hexdigest()
    assert csv_hash == json.loads((BEES/"Sources.json").read_bytes())["csv"]["sha256"]
    rows = list(csv.DictReader(DATA.read_text("utf-8-sig").splitlines()))
    times = [datetime.fromisoformat(r["hour_utc"]) for r in rows]
    assert len(times)==len(set(times))==632 and times==sorted(times)
    assert Counter((b-a)//HOUR for a,b in zip(times,times[1:])) == {1:629,15:1,76:1}
    result = {"scope":"Observed marks above original USD allocations. Undated fills and individual expenses are unknown.",
              "units":"USD cents. UTC. Above is strict. Consecutive runs break at gaps.",
              "source_sha256":csv_hash, "reader_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    for name,base in (("breezy",33300),("bizzy",33300),("boozy",33300),("total",99900)):
        marks = {t:cents(r[name+"_usd"]) for t,r in zip(times,rows,strict=True)}
        case = result[name] = record(marks,base)
        print(name,case["peak_cents"],case["peak_utc"],case["end_mark_cents"],
              case["above"],len(case["consecutive_runs_above"]),case["longest_above"],
              len(case["positive_days_utc"]),case["complete_midnight_intervals"])
    dest = HERE/"Bee-windows.json"
    data = (json.dumps(result,indent=2)+"\n").encode()
    if dest.exists():
        assert dest.read_bytes()==data, "Preserve previous results."
    else:
        with dest.open("xb") as f:
            f.write(data)


if __name__=="__main__":
    main()
