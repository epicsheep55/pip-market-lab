"""Step 5 historical stress check. Never generates prices, trades or fresh evidence."""
from collections import Counter
import csv
from decimal import Decimal as D, getcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROOF = "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3"
FEEDS, WINDOWS, FEES = ("kucoin", "binance"), ("full", "restart"), ("0", "200")
MATCHED = tuple(product(WINDOWS, FEEDS, FEES))
OWNERS = ("breadth", "extension", "omit_jump", "drawdown", "peer_drop",
          "concentration", "median_day", "horizons")
getcontext().prec = 50


def require(ok, why):
    if not ok:
        raise ValueError(why)


def pinned(path, wanted):
    require(path == path.resolve() and path.is_relative_to(ROOT) and path.is_file(), "wrong source")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == wanted, f"source changed: {path.name}")
    return raw


def decode(raw):
    stream = csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(stream.fieldnames and len(set(stream.fieldnames)) == len(stream.fieldnames), "bad header")
    rows = list(stream)
    require(rows and all(None not in r and None not in r.values() for r in rows), "ragged table")
    return rows


def source():
    folder = ROOT / "source"
    proof = json.loads(pinned(folder / "Agreement.json", PROOF))
    receipt = json.loads(pinned(folder / "Receipt.json", proof["primary"]))
    tables = []
    for tag in ("Accounts", "Sales", "Reviews"):
        name = tag + ".csv"
        records = decode(pinned(folder / name, receipt["files"][name]))
        require(len(records) == proof[tag.lower()] == receipt["sizes"][tag], "source size mismatch")
        tables.append(records)
    return proof, receipt, tables


def module(owner):
    require(owner in OWNERS or owner == "critic", "unexpected module")
    path = HERE / owner / ("independent.py" if owner == "critic" else "module.py")
    return run_path(str(path))


def decide(cases):
    """One verdict per matched feed, window and charge, never pooled."""
    require(len(cases) == len(MATCHED), "missing case")
    details, flags = [], {}
    for k in MATCHED:
        window, feed, micro = k
        row, daily = cases[k]
        require(row["missing"] == row["unresolved"] == "0", "unpriced account")
        cash, passive, best, coin = (D(row[f]) for f in ("cash", "passive", "no_best", "no_asset"))
        n = int(row["sales"])
        require(n >= 0 and all(v.is_finite() for v in (cash, passive, best, coin, daily)),
                "invalid balance or sales count")
        require(passive > 0 and daily >= 0 and cash >= max(best, coin), "invalid comparator")
        tests = dict(cash=cash > 8, passive=cash > passive, daily=cash > daily)
        if window == "full":
            tests.update(sales=n >= 100, best=best > 8, coin=coin > 8)
        flags["|".join(k)] = tests
        details.append(dict(window=window, feed=feed, micro=micro, sales=n, cash=str(cash),
                            passive=str(passive), daily=str(daily), over_cash=str(cash - 8),
                            over_passive=str(cash - passive), over_daily=str(cash - daily),
                            no_best=str(best), no_asset=str(coin), top=row["top"],
                            failed="|".join(t for t, ok in tests.items() if not ok)))
    return details, flags


def historical(subject, details, flags):
    require(len(details) == 8 and set(flags) == {"|".join(k) for k in MATCHED}, "missing tests")
    full = {k: v for k, v in flags.items() if k.startswith("full|")}
    restart = {k: v for k, v in flags.items() if k.startswith("restart|")}
    summary = {}
    for label, group in (("full", full), ("restart", restart)):
        summary[label] = {name: {"met": sum(row[name] for row in group.values()),
                                 "checked": len(group)}
                          for name in next(iter(group.values()))}
    return dict(subject=subject, scope="Historical simulations on two feeds over the same dates",
                verified_new_round_trips=0, new_data_tests_passed=0,
                independent_new_periods=0, actual_venue_expenses="unknown",
                live_authority=False, reranked_without_leader="not tested here",
                historical_pass=all(all(f.values()) for f in flags.values()),
                summary=summary, tests=flags)


def check():
    proof, receipt, tables = source()
    accounts, sales, reviews = tables
    reports = {}
    for owner in OWNERS:
        result = module(owner)["check"](*tables)
        require(isinstance(result.get("passed"), bool) and result["checked"] > 0,
                f"{owner} returned no checks")
        if owner not in ("omit_jump", "drawdown", "peer_drop"):
            require(result["passed"], f"{owner}: {result.get('error', result.get('reason'))}")
        reports[owner] = result
    require(reports["breadth"]["fresh"] == 0 and not reports["horizons"]["fresh_evidence"],
            "historical overlap relabeled")
    require(Counter(r["status"] for r in reviews) == proof["decisions"], "review mismatch")
    index = {(r["window"], r["signal"], r["micro"], r["mode"]): r for r in accounts
             if r["signal"] == r["execution"]}
    require(len(index) == 16, "incomplete matched accounts")
    cases = {k: (index[(*k, "continuation")], D(index[(*k, "daily")]["cash"])) for k in MATCHED}
    details, flags = decide(cases)
    # Reconstruct each condition using the designated primary modules.
    primary = {}
    for case in reports["omit_jump"]["cases"]:
        key = (case["window"], case["source"], case["micro"])
        require(case["complete"], "incomplete comparison")
        f = {name: case["flags"][name] for name in ("cash", "passive", "daily")}
        if key[0] == "full":
            group = "/".join(key[1:])
            f.update(sales=case["flags"]["sales_100"],
                     best=D(reports["drawdown"]["full_matched_no_best"][group]) > 8,
                     coin=reports["peer_drop"]["matched"][group]["pass"])
        primary["|".join(key)] = f
    critic = module("critic")["independent"](accounts, sales)
    require(flags == primary == critic == receipt["tests"], "condition disagreement")
    require(sum(map(len, flags.values())) == 36, "incomplete condition set")
    require(reports["peer_drop"]["full_above_8"] == proof["profitable_without_strongest_asset"],
            "asset exclusion disagreement")
    result = historical("source/continuation", details, flags)
    require(result["historical_pass"] == receipt["passed"] == proof["passed"], "decision mismatch")
    result.update(source_sha256=PROOF, files=receipt["files"], modules=reports,
                  independent_conditions=36, matched_accounts=16, crossed_diagnostic_accounts=16)
    return details, result


def publish(details, result, record, stem="Source"):
    require(stem in ("Source", "Weekly"), "unknown target")
    text = StringIO(newline="")
    out = csv.DictWriter(text, fieldnames=list(details[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(details)
    content = {stem + ".csv": text.getvalue().encode("utf-8"),
               stem + ".json": (json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True,
                                           allow_nan=False) + "\n").encode("utf-8")}
    if record:
        require(not any((HERE / name).exists() for name in content), "preserve earlier report")
    for name, payload in content.items():
        if record:
            with (HERE / name).open("xb") as handle:
                handle.write(payload)
        require((HERE / name).read_bytes() == payload, f"report mismatch {name}")
        print(name, sha256(payload).hexdigest())
    print("Historical screen", result["historical_pass"], "fresh evidence", 0)


def guard():
    require(__debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site, "run with Python 3.12 -B -I -S")
    require(sys.argv[1:] in (["record"], ["verify"]), "expected record or verify")


if __name__ == "__main__":
    guard()
    publish(*check(), sys.argv[1] == "record")
