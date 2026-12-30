"""Produce a self-contained browser view of the sealed PIP-281 paths."""
import csv
from decimal import Decimal as D, ROUND_HALF_EVEN
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SUMMARY = "1ec48422e7c7d0d7b3c87081b8e3745119604f1f644e76fec373ca9544ae67b4"
ACCOUNT = ("supplied", "prefunded", "income", "paid", "gap", "phase_gain", "phase_fees", "switch_wealth",
           "final_cash", "carry", "pending", "final_wealth", "wealth_change", "gain", "fees")
MONTH = ("income", "carry_open", "released", "paid", "carry", "allocated", "gain", "closing", "fees", "gap")


def sha(f):
    return hashlib.sha256((HERE / f).read_bytes()).hexdigest()


def put(name, value):
    target = HERE / name
    assert target == target.resolve() and target.parent == HERE
    data = value.encode("utf-8")
    if not target.exists():
        with target.open("xb") as f:
            f.write(data)
    assert data == target.read_bytes()


def usd(value):
    return int((D(value) * 100).to_integral_value(rounding=ROUND_HALF_EVEN))


def scan(name):
    with (HERE / name).open(newline="", encoding="ascii") as f:
        for r in csv.DictReader(f):
            if r["start"] == "2017-01" and r["policy"] in ("bridge", "original") and r["contribution"] != "0":
                scenario = r["omit"] if r["omit"] != "none" else r["shock"]
                yield "|".join([r["strategy"], r["contribution"], r["cost"], scenario]), r


def payload():
    assert sha("Summary.json") == SUMMARY
    files = json.loads((HERE / "Summary.json").read_text("ascii"))["files"]
    assert all(sha(k) == v for k, v in files.items())
    cases, refs = {}, {}
    for label, r in scan("Accounts.csv"):
        if r["policy"] == "bridge":
            assert label not in cases
            data = {k: usd(r[k]) for k in ACCOUNT}
            data.update(full=int(r["full"]), omission=[r["omit_from"], r["omit_to"]], rows=[])
            cases[label] = data
        else:
            assert label not in refs
            refs[label] = {k: usd(r[k]) for k in ("gap", "gain", "wealth_change", "fees")} | {"full": int(r["full"])}
    for label, r in scan("Months.csv"):
        if r["policy"] == "bridge" and int(r["n"]) > 60:
            data = [r["deadline"], r["release_day"]] + [usd(r[k]) for k in MONTH]
            data.append(int(float(r["income"]) + float(r["gain"]) >= 4000))
            cases[label]["rows"].append(data)
    assert len(cases) == len(refs) == 168
    for label, obj in cases.items():
        obj["original"] = refs[label]
        records = obj["rows"]
        assert len(records) == 54 and records[0][0] == "2022-01-31" and records[-1][0] == "2026-06-30"
        assert sum(r[5] == 400000 for r in records) == obj["full"]
        assert sum(r[5] for r in records) == obj["paid"] == 21600000 - obj["gap"]
        assert sum(r[2] for r in records) == obj["income"]
        for i, row in enumerate(records):
            day, date, pay, carry_in, release, paid, carry, pending, gain, portfolio, fees, gap, enough = row
            assert date <= day and bool(date) == bool(release)
            assert carry_in == (records[i - 1][6] if i else obj["prefunded"])
            assert release == (records[i - 1][7] if i else 0)
            assert pay + carry_in + release == carry + paid and paid + gap == 400000
            assert pending == 0 or portfolio >= obj["supplied"]
        assert records[-1][6] == obj["carry"] and records[-1][7] == obj["pending"]
        assert abs(obj["switch_wealth"] + obj["wealth_change"] - obj["final_wealth"]) <= 1
        assert obj["phase_gain"] + obj["income"] - obj["paid"] == obj["wealth_change"]
    return json.dumps(cases, separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
    source = (HERE / "View.template").read_text("utf-8")
    raw = payload()
    assert source.count("@@PAYLOAD@@") == 1 and "<" not in raw
    put("Bills.html", source.replace("@@PAYLOAD@@", raw))
    print(sha("Bills.html"))
