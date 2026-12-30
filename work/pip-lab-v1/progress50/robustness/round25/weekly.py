"""Apply the same matched stress checks to the released weekly spending trial."""
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stress import (MATCHED, PROOF, ROOT, decode, decide, guard, historical, module,
                    pinned, publish, require, source)

IDEAS = ROOT / "ideas" / "round25"


def matched(tables):
    return [[r for r in rows if r["signal"] == r["execution"] and r["mode"] == "daily"]
            for rows in tables]


def key(row):
    return row["window"], row["signal"], row["micro"]


def prepare(tables, released):
    """Map the candidate to the comparison slot. Its exit is always daily."""
    base, candidate = matched(tables), []
    for rows in released:
        converted = []
        for row in rows:
            require("mode" not in row and not {"signal", "execution"} & row.keys(), "mixed schemas")
            copy = dict(row, signal=row["feed"], execution=row["feed"], mode="continuation")
            require(key(copy) in MATCHED, "unknown trial account")
            if "entry" in row:
                require(row.get("extended", "0") == "0", "weekly trial cannot extend a sale")
                copy["extended"] = "0"
            if "cash" in row:
                require(row.get("extensions", "0") == "0", "unexpected extensions")
                copy["extensions"] = "0"
            converted.append(copy)
        candidate.append(converted)
    baseline = {key(r): r for r in base[0]}
    cases = {}
    for account in candidate[0]:
        k = key(account)
        require(k not in cases, "duplicate weekly account")
        reference = baseline[k]
        require(account["missing"] == account["unresolved"] == "0", "unresolved trial")
        require(D(account["passive"]) == D(reference["passive"]) and
                D(account["control"]) == D(reference["cash"]), "comparator changed")
        cases[k] = account, D(reference["cash"])
    require(set(cases) == set(MATCHED), "missing weekly account")
    original = {(key(r), r["decision"]): r["symbol"] for r in base[2]}
    revised = {(key(r), r["decision"]): r["symbol"] for r in candidate[2]}
    require(original == revised and len(original) == len(candidate[2]) == len(base[2]),
            "unshared or duplicate calendar")
    statuses = Counter(r["status"] for r in candidate[2])
    require(set(statuses) <= {"blank", "busy", "late", "budget", "close", "open", "bought"},
            "unknown weekly decision status")
    require(len(candidate[1]) == statuses["bought"], "incomplete settlement")
    return cases, [x + y for x, y in zip(base, candidate, strict=True)], statuses


def check(pin):
    # Only accept an independently reconciled release, never draft simulation folders.
    agreement = json.loads(pinned(IDEAS / "Agreement.json", pin))
    files = agreement["files"]
    released = [decode(pinned(IDEAS / name, files[name]))
                for name in ("Accounts.csv", "Sales.csv", "Reviews.csv")]
    _, _, source_tables = source()
    cases, tables, statuses = prepare(source_tables, released)
    details, flags = decide(cases)
    mappings = dict(above_cash="cash", above_passive="passive", above_daily="daily",
                    no_best="best", no_asset="coin", sales="sales")
    recorded = {k: {mappings[field]: value for field, value in v["tests"].items()}
                for k, v in agreement["comparisons"].items()}
    comparison = module("critic")["independent"](*tables[:2])
    require(flags == recorded == comparison, "weekly test mismatch")
    diagnostics = {}
    for owner in ("concentration", "median_day", "horizons"):
        report = module(owner)["check"](*tables)
        require(report["passed"] and report["checked"] > 0, f"{owner} weekly reconciliation failed")
        # Use a distinct output name for the proposal, including in composite display keys.
        diagnostics[owner] = json.loads(json.dumps(report).replace("continuation", "weekly_cap_daily"))
    report = historical("ideas/round25 weekly cap with daily exit", details, flags)
    report.update(source_sha256=PROOF, agreement_sha256=pin, files=files,
                  modules=diagnostics, independent_conditions=sum(map(len, flags.values())),
                  matched_accounts=16, crossed_diagnostic_accounts=0, trial_reviews=dict(statuses))
    return details, report


if __name__ == "__main__":
    guard()
    pin = (HERE / "Weekly.sha256").read_text(encoding="ascii").strip()
    publish(*check(pin), sys.argv[1] == "record", "Weekly")
