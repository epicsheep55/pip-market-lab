"""PIP-287. Reconcile the pre-scored independent ledger with the operator files."""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import HOME, LAB, check, output, sha
from replicate import freeze

PRIMARY = HOME.parent / "results"
CROSS = HOME.parent / "cross"
EVIDENCE = {
    HOME / "Rebuilt.json": "c784d113071e03b55bd43a6be0210c76cf3f931196e962146a8c445adcf84072",
    PRIMARY / "Evidence.json": "542f8be59dab6db9fcc29ec979dc4a08697370fbb7e47897f0cc1b6a8e9904a9",
    CROSS / "Evidence.json": "ba2cced099433c62aac5ab6740fdecee0a9a9380a0a5b3dea5590885ebb48f96",
}


def validate():
    for file, digest in EVIDENCE.items():
        check(sha(file) == digest, "changed receipt")
        evidence = json.loads(file.read_bytes())
        folder = file.parent
        if folder == HOME:
            check(sha(HOME/"Seal.json") == evidence["protocol"] and
                  json.loads((HOME/"Seal.json").read_bytes())["files"] == freeze(), "own lock")
        else:
            seal = (HOME.parent if folder == PRIMARY else CROSS) / "Seal.json"
            check(sha(seal) == evidence["seal"], "lock")
            for k, expected in json.loads(seal.read_bytes())["files"].items():
                check(sha(LAB/k) == expected, "input " + k)
        for key, expected in evidence.get("sha256", evidence.get("csv_sha256")).items():
            check(sha(folder/(key if key.endswith(".csv") else key+".csv")) == expected, key)
    drop = json.loads((HOME/"Rebuilt.json").read_bytes())["diagnostic_exclusion"]
    check(drop == json.loads((PRIMARY/"Evidence.json").read_bytes())["retrospective"]["best_three"]
          == json.loads((CROSS/"Evidence.json").read_bytes())["excluded"]["no_best"], "exclusion")


def rows(where, tag):
    with (where/(tag+".csv")).open(encoding="ascii", newline="") as fp:
        yield from csv.DictReader(fp)


def indexed(data, fields):
    by = {}
    for r in data:
        key = tuple(r[k] for k in fields.split())
        check(key not in by, "non-unique key")
        by[key] = r
    return by


def january(row):
    return row["start"].endswith("-01") and row["months"] == "12"


def comparisons():
    fields = "strategy cost start months"
    individual = (dict(r, year=r["start"][:4], symbol=r["ticker"], end_net=r["cash"])
                  for r in rows(CROSS, "Outcomes") if january(r))
    counts = (dict(r, year=r["start"][:4], repeated=r["paired_both"] if r["paired"] != "0" else "",
                   top_repeated=r["top_paired_both"] if r["paired"] != "0" else "",
                   hit_names=r["winners"], top_hit_names=r["successful_leaders"], repeated_names=r["both_names"])
              for r in rows(CROSS, "Starts") if january(r))
    positions = (dict(r, first=r["entered"], last=r["exited"], tickets=str(int(r["buys"])+int(r["sales"])),
                      gross=float(r["net"])+float(r["fees"])) for r in rows(PRIMARY, "Holdings")
                 if r["strategy"] in {"drift", "resize"})
    choices = (dict(r, base=r["begin"], prior_sessions=r["sessions"]) for r in rows(PRIMARY, "Signals"))
    yield "Accounts", fields, rows(PRIMARY, "Accounts")
    yield "Months", "strategy cost month", rows(PRIMARY, "Months")
    yield "Omissions", fields+" kind removed", rows(PRIMARY, "Omissions")
    yield "Pilot", fields, rows(PRIMARY, "Small")
    yield "Signals", "year group", choices
    yield "Holdings", "strategy cost ticker first last", positions
    yield "January", "year cost symbol", individual
    yield "Frequency", "year cost group", counts


def compare():
    money = set("cash net fees turnover daily_min daily_max opening closing worst gross end_net".split())
    ratios = {"drawdown", "max_weight"}
    names = {"hit_names", "top_hit_names", "repeated_names"}
    renamed = {"peak": "peak_date", "trough":"trough_date", "largest":"max_name",
               "largest_day":"max_date", "worst":"worst_net"}
    totals, errors, max_delta = {}, Counter(), defaultdict(float)
    examples = {}
    for tag, fields, data in comparisons():
        by = indexed(rows(HOME, tag), fields)
        target = indexed(data, fields)
        check(by.keys() == target.keys(), "missing or extra rows " + tag)
        totals[tag] = len(by)
        for key, row in by.items():
            other = target[key]
            for name, reference in row.items():
                if tag == "Holdings" and name == "removed":
                    continue
                actual = other[renamed.get(name, name)]
                if name in money | ratios:
                    delta = abs(float(reference) - float(actual))
                    ok = delta < (1.e-8 if name in ratios else 1.e-5)
                    max_delta[name] = max(max_delta[name], delta)
                elif name in names:
                    ok = sorted(actual.split("+")) == sorted(reference.split("+"))
                else:
                    ok = reference == actual
                if not ok:
                    label = f"{tag}.{name}"
                    errors[label] += 1
                    examples.setdefault(label, (key, reference, actual))
    if errors:
        print("discrepancies", errors, examples)
        raise ValueError("review mismatch")
    return dict(rows=totals, absolute_error_max=dict(max_delta), discrepancies=dict(errors),
                dollar_tolerance=1.e-5, fractional_tolerance=1.e-8, discrete_tolerance=0,
                holdings_scope="45 uninterrupted positions per five-stock rule and cost",
                individual_scope="ten January stock years and nine consecutive January year pairs per cost",
                receipts={f.relative_to(LAB).as_posix(): h for f,h in EVIDENCE.items()},
                code=sha(HOME/"match.py"))


if __name__ == "__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12),
          "requires Python 3.12 -B -I -S")
    validate()
    receipt = compare()
    print("matched", receipt["rows"], "receipt", output("Match.json", receipt))
