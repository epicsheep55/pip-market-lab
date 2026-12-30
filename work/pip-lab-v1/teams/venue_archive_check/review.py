"""Review only explicitly designated public protocol files and the saved public archive."""
from __future__ import annotations

import argparse
import json
import runpy
import sys
from datetime import UTC, datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ARCHIVE = LAB / "venue_public"
L = runpy.run_path(str(HERE / "ledger.py"))
digest = L["identify"]
require = L["require"]
read = L["file_bytes"]
decode = L["K"]["decoded"]
ORIGINAL_PLAN = "44f9a8450a7a3d146935756da829f67ba3900feb83a4c29993cc74cd54cea338"


def json_object(data):
    obj = decode(data)
    require(type(obj) is dict, "expected JSON object")
    for mapping in (obj, *(v for v in obj.values() if isinstance(v, dict))):
        require(list(mapping) == sorted(mapping), "noncanonical key order")
    return obj


def equal_objects(actual, expected):
    # Numeric zero or one in place of a boolean must fail, unlike dict == dict.
    require(L["contract_bytes"](actual) == L["contract_bytes"](expected),
            "independent result differs from supplied JSON")


def protocol_digest(lab, name):
    path = Path(name)
    require(not path.is_absolute() and not path.drive and ".." not in path.parts
            and path.as_posix() == name and path.suffix in (".md", ".json"),
            "invalid public protocol path")
    absolute = (lab / path).resolve()
    require(absolute.is_relative_to(lab) and absolute == lab / path,
            "unexpected public protocol location")
    return digest(read(absolute))


def seal_inputs(root, lab, names, plan_hash=ORIGINAL_PLAN):
    require(len(set(names)) == len(names) and len(names) >= 2, "expected distinct replay protocols")
    payload = read(root / "Freeze.json")
    frozen = json_object(payload)
    require(set(frozen) == {"files", "protocols", "time"}, "unexpected freeze fields")
    require(type(frozen["time"]) is int and
            int(L["K"]["END"].timestamp()) * 1000 <= frozen["time"] < 10**13, "bad freeze time")
    local_hashes = {name: digest(read(root / name)) for name in ("Plan.md", "collect.py", "tests.py")}
    require(local_hashes["Plan.md"] == plan_hash, "operator plan differs from reviewed contract")
    equal_objects(frozen["files"], local_hashes)
    equal_objects(frozen["protocols"], {name: protocol_digest(lab, name) for name in names})
    return digest(payload), frozen


def evidence(root, lab, names, plan_hash=ORIGINAL_PLAN):
    seal, frozen = seal_inputs(root, lab, names, plan_hash)
    manifest_bytes = read(root / "Manifest.json")
    expected, report = L["capture"](root, seal)
    equal_objects(json_object(manifest_bytes), expected)
    require(frozen["time"] <= report["ledger"][0]["sent_ms"], "first call precedes freeze")
    require(seal_inputs(root, lab, names, plan_hash)[0] == seal, "freeze changed during check")
    require(manifest_bytes == read(root / "Manifest.json"), "manifest changed during check")
    attempted = [r for r in report["ledger"] if r["state"] != "unattempted"]
    starts = [r["sent_ms"] for r in attempted]
    require(attempted[-1]["received_ms"] <= int(datetime.now(UTC).timestamp() * 1000),
            "receipt dated in the future")
    report.update({
        "manifest_sha256": digest(manifest_bytes), "manifest_match": True, "freeze_sha256": seal,
        "frozen_inputs": frozen, "all_raw_reproduced": not expected["stopped"],
        "complete_coverage": report["missing"] == 0,
        "min_start_spacing_ms": min((b - a for a, b in zip(starts, starts[1:])), default=None),
        "needs_turnover_review": bool(report["turnover_exceptions"]),
    })
    return report


def reviewer_hashes():
    initial = decode(read(HERE / "Initial.json"))
    for name, expected in initial["files"].items():
        require(name in ("Plan.md", "challenge.py", "kline.py", "table.py", "table_challenge.py")
                and digest(read(HERE / name)) == expected, "initial parser drift")
    return {p.name: digest(read(p)) for p in sorted(HERE.glob("*.py")) +
            [HERE / name for name in ("Initial.json", "Plan.md", "Contract.md")]}


def main():
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, "use Python 3.12 -B -I -S")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", nargs="+", help="expected public replay plan or receipt relative to lab")
    parser.add_argument("--save", action="store_true", help="write a new dated receipt without overwriting")
    args = parser.parse_args()
    source_hashes = reviewer_hashes()
    report = evidence(ARCHIVE, LAB, args.protocol)
    require(source_hashes == reviewer_hashes(), "reviewer changed during check")
    now = datetime.now(UTC)
    report.update({"checked_utc": now.isoformat(), "reviewer_inputs": source_hashes,
                   "python": sys.version.split()[0]})
    if args.save:
        target = HERE / ("Verified-" + now.strftime("%Y%m%dT%H%M%SZ") + ".json")
        with target.open("x", encoding="ascii", newline="\n") as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
        print(target.name, digest(read(target)))
    print(json.dumps({k: report[k] for k in ("attempts", "raw_matched", "page_counts", "rows",
                     "missing", "shared_hours", "needs_turnover_review", "manifest_match",
                     "min_start_spacing_ms", "manifest_sha256")}, sort_keys=True))


if __name__ == "__main__":
    main()
