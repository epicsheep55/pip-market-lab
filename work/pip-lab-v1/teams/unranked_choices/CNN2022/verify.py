"""Offline input check for the seven unnamed ranks. No portfolio scoring."""
import csv
import datetime as dt
import hashlib
import json
import sys
from decimal import Decimal as D
from pathlib import Path

here = Path(__file__).resolve().parent


def rows(file):
    with (here / file).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def checksum(file):
    return hashlib.sha256((here / file).read_bytes()).hexdigest()


def load(file):
    return json.loads((here / file).read_text(encoding="utf-8-sig"))


def validate():
    assert sys.version_info[:2] == (3, 12) and __debug__
    frozen = load("../Freeze.json")
    selection = load("SelectionLock.json")
    assert frozen["sha256"]["Plan.md"] == checksum("../Plan.md")
    assert selection["sha256"] == checksum("Selections.csv")
    assert dt.datetime.fromisoformat(frozen["utc"]) < dt.datetime.fromisoformat(selection["utc"])
    published = rows("Selections.csv")
    outcomes = rows("Outcomes.csv")
    names = "MPC XOM SLB APA FSLR HAL MRO".split()
    controls = [r for r in rows("../../company_price_source/PublicChecks.csv")
                if r["ticker"] in names and r["year"] == "2023"]
    assert sorted(r["ticker"] for r in controls) == ["MPC", "SLB", "XOM"]
    index, = [r for r in rows("../../published_leaders/Index.csv") if r["year"] == "2023"]
    assert (index["start"], index["end"]) == ("2022-12-30", "2023-12-29")
    report = (here / "README.md").read_text(encoding="utf-8")
    table = [line for line in report.splitlines() if line.startswith("| [")]
    result = {}
    for k, a, b, line in zip(names, published, outcomes, table, strict=True):
        assert a["ticker"] == b["ticker"] == k and a["rank"] == b["rank"] == ""
        assert a["signal_year"] == b["signal_year"] == "2022" and not b["percent"]
        assert a["published"] == "2022-12-29" < index["start"]
        assert a["url"] in report and b["source"] in line
        assert b["method"] == "graph" and b["source"].startswith("https://www.sec.gov/Archives/")
        digits = 0 if k in ("XOM", "FSLR", "MRO") else 2
        x, y, p = [D(b[field]) for field in ("start", "end", "precision")]
        assert x > 0 and y > 0 and p == D(10) ** -digits
        assert x.as_tuple().exponent == y.as_tuple().exponent == -digits
        low = 100 * ((y-p/2)/(x+p/2)-1)
        high = 100 * ((y+p/2)/(x-p/2)-1)
        gross = 100 * (y/x-1)
        fields = [field.strip().replace("−", "-") for field in line.split("|")]
        assert fields[2:4] == [str(x), str(y)]
        assert fields[4] == f"{gross:+.3f}%"
        assert fields[5] == f"{low:+.3f}% to {high:+.3f}%"
        result[k] = dict(percentage=str(gross), minimum=str(low), maximum=str(high))
        for r in controls:
            if k != r["ticker"]:
                continue
            assert r["start"] == index["start"] and r["end"] == index["end"]
            ref = D(r["external_pct"])
            assert abs(ref-D(r["archive_pct"])) <= D("0.005")
            assert low-D("0.25") <= ref <= high+D("0.25")
            result[k].update(prior=str(ref), difference_pp=str(gross-ref),
                             inside_source_rounding=low <= ref <= high)
    sources = ["../Freeze.json", "../Plan.md", "Selections.csv", "SelectionLock.json",
               "../../published_leaders/Index.csv", "../../company_price_source/PublicChecks.csv",
               "Outcomes.csv", "README.md", "verify.py"]
    return {"sha256": {f: checksum(f) for f in sources}, "results": result}


if __name__ == "__main__":
    actual = validate()
    if sys.argv[1:] == ["--seal"]:
        with (here / "Receipt.json").open("x", encoding="utf-8") as stream:
            json.dump(dict(utc=dt.datetime.now(dt.UTC).isoformat(), **actual), stream, indent=2)
    else:
        assert len(sys.argv) == 1
    stored = load("Receipt.json")
    assert dt.datetime.fromisoformat(stored.pop("utc")) > dt.datetime.fromisoformat(load("SelectionLock.json")["utc"])
    assert actual == stored
    print("Verified seven company-years, three earlier comparisons and nine source hashes.")
