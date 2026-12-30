"""PIP-292. Pin two public metadata sources in memory and use only local prices."""
import csv
import datetime
from fractions import Fraction
import hashlib
import io
import json
import math
from pathlib import Path
import sys
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
BASE = LAB / "multi_asset"
URL = "https://raw.githubusercontent.com/"
INTERVALS = URL + "fja05680/sp500/master/S%26P%20500%20Ticker%20Intervals.csv"
CATALOG = URL + "HerdingAI/stock-price-returns/main/output/universe.csv"
SIGNALS = LAB / "teams/company_only/results/Signals.csv"
DATA = BASE / "Daily.parquet"
CALENDAR = BASE / "Adjusted.csv"
PINS = {
    CATALOG: "31273e3a25b66ca62734c2eb371b4c3786c13670d83ced226d7d7e7067c1b26a",
    INTERVALS: "d07aeb03c410cf039c2e08ed640a467bbb39488a0cc916a31b9865d3aa6f6aff",
    CALENDAR: "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
    DATA: "89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b",
    SIGNALS: "452107c270438f74732416234a5a7b32144f30d5ff2da3f2ec46ee49a2286985",
    HERE/"Plan.md": "545037006ad82f252dd2c8b88768b18dd7d2f258d5e82c765b2126de672e1d91",
}
def sha(data):
    return hashlib.sha256(data).hexdigest()

def load(source):
    if isinstance(source, Path):
        data = source.read_bytes()
    else:
        with urlopen(source, timeout=30) as reply:
            assert reply.url == source and reply.status == 200
            data = reply.read(60001)
    assert sha(data) == PINS[source], source
    return data if source == DATA else list(csv.DictReader(io.StringIO(data.decode("utf8"))))

def included(periods, day):
    labels = [r["ticker"].replace(".", "-") for r in periods
              if r["start_date"] <= day < (r["end_date"] or "9999")]
    assert len(set(labels)) == len(labels)
    return set(labels)

def ratio(values, window):
    if all(values[i] is not None and math.isfinite(values[i]) and values[i] > 0 for i in window):
        return Fraction(values[window[-1]]) / Fraction(values[window[0]])

def save(name, obj):
    blob = (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode("ascii")
    target = HERE / name
    assert target.resolve().parent == HERE
    if not target.exists():
        with target.open("xb") as dest:
            dest.write(blob)
    assert target.read_bytes() == blob, "preserve existing report"
    return sha(blob)

def run():
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    load(HERE/"Plan.md")
    sys.path.insert(0, str(BASE/"vendor"))
    import pyarrow as pa
    from pyarrow.parquet import ParquetFile
    assert pa.__version__ == "20.0.0"
    roster = load(INTERVALS)
    tickers = sorted(r["ticker"] for r in load(CATALOG) if r["asset_class"] == "Equity (single stock)")
    assert len(tickers) == len(set(tickers)) == 128 and len(roster) == 1421
    cal = [r["Date"] for r in load(CALENDAR)]
    assert len(cal) == 2902 and cal == sorted(set(cal))
    file = ParquetFile(pa.BufferReader(load(DATA)))
    table = file.read(columns=["Date"]+tickers, use_threads=False).to_pydict()
    days = [d.date().isoformat() if isinstance(d, datetime.datetime) else d.isoformat() for d in table.pop("Date")]
    assert days == sorted(set(days)) and set(cal) <= set(days) and sorted(table) == tickers
    locations = {d:i for i,d in enumerate(days)}
    generated = []
    for year in range(2016,2027):
        entry = next(d for d in cal if int(d[:4]) == year)
        lo = max(d for d in cal if int(d[:4]) == year-2)
        hi = cal[cal.index(entry)-1]
        assert lo[5:7] == hi[5:7] == "12" and hi < entry
        window = [locations[d] for d in cal if lo <= d <= hi]
        members = included(roster, hi)
        available = {s:q for s in tickers if (q:=ratio(table[s], window)) is not None}
        ranking = sorted(available, key=lambda s:(-available[s],s))
        narrowed = [s for s in ranking if s in members]
        corrupted = table[ranking[0]].copy()
        corrupted[window[len(window)//2]] = None
        assert ratio(corrupted, window) is None
        def snapshot(order):
            return {label:float(100*(available[label]-1)) for label in order[:5]}
        generated.append(dict(year=year, begin=lo, signal=hi, effective=entry, sessions=len(window),
            eligible=len(ranking), top="+".join(ranking[:5]), excluded="+".join(sorted(set(tickers)-available.keys())),
            all_pct=snapshot(ranking), members=len(members), raw_matches=len(members.intersection(tickers)),
            matched=len(narrowed), unmatched_complete_history=sorted(available.keys()-members),
            filtered_pct=snapshot(narrowed), dropped=sorted(set(ranking[:5])-set(narrowed[:5]))))
    baseline = [row for row in load(SIGNALS) if row["group"] == "all"]
    for result, ref in zip(generated,baseline,strict=True):
        for column in "year begin signal effective sessions eligible top excluded".split():
            assert str(result[column]) == ref[column], (column,result["year"])
    summary = {col:sum(row[col] for row in generated) for col in ["members","raw_matches","eligible","matched"]}
    summary["changed_years"] = [row["year"] for row in generated if row["dropped"]]
    summary["changed_slots"] = sum(len(row["dropped"]) for row in generated)
    assert (summary["members"],summary["matched"]) == (5546,1323)
    digest = save("Rebuilt.json",dict(summary=summary, rows=generated))
    record = dict(interpreter=sys.version.split()[0], reader=pa.__version__, script=sha(Path(__file__).read_bytes()),
                  rebuilt=digest, inputs={(k.relative_to(LAB).as_posix() if isinstance(k,Path) else k):v for k,v in PINS.items()})
    print(save("Receipt.json",record))
    print(summary)
    for r in generated:
        print(r["year"], r["all_pct"], r["filtered_pct"], r["matched"], r["unmatched_complete_history"])

if __name__ == "__main__":
    run()
