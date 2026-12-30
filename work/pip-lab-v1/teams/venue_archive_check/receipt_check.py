"""Supplement PIP-216's frozen independent parser with the local start-marker check."""
import argparse
import json
import runpy
import sys
from datetime import UTC, datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
V = runpy.run_path(str(HERE / "review.py"))
L = V["L"]
digest, read, require = V["digest"], V["read"], V["require"]
PREFLIGHT = "735bcfa0d1d3637c7e1ae660968d27f2156d6bb7cf4e656aba52dbae718b62ba"


def validate_preflight():
    before = read(HERE / "Preflight.json")
    require(digest(before) == PREFLIGHT, "preflight report changed")
    prior = V["decode"](before)
    hashes = V["reviewer_hashes"]()
    for name, expected in prior["reviewer"].items():
        require(hashes.get(name) == expected, "reviewer differs from tested copy")
    return hashes


def compact_record(path):
    body = read(path)
    data = V["json_object"](body)
    require(body == L["contract_bytes"](data), "record serialization differs")
    return data, digest(body)


def check_marker(root, report):
    started, stamp = compact_record(root / "Started.json")
    frozen, seal = compact_record(root / "Freeze.json")
    _, manifest = compact_record(root / "Manifest.json")
    require(set(started) == {"time", "seal"} and type(started["time"]) is int,
            "unexpected start marker")
    require(started["seal"] == report["freeze_sha256"] == seal, "different start seal")
    require(manifest == report["manifest_sha256"], "different manifest")
    require(frozen["time"] <= started["time"] <= report["ledger"][0]["sent_ms"],
            "start outside acquisition interval")
    return {"started_sha256": stamp, "started_ms": started["time"]}


def check_numeric_widths(root, report):
    longest = 0
    exponent = 0
    reviewed = 0
    for line in report["ledger"]:
        if line["state"] != "ok":
            continue
        rows = L["K"]["envelope"](read(root / "raw" / line["file"]), line["raw_sha256"])
        for row in rows:
            for source in row[1:]:
                power = source.lower().partition("e")[2].lstrip("+-")
                longest = max(longest, len(source))
                exponent = max(exponent, len(power))
                reviewed += 1
    require(reviewed == report["rows"] * 6, "wrong number of price and amount cells")
    require(longest <= 72 and exponent <= 3, "collector character limits exceeded")
    return {"numeric_fields_checked": reviewed, "max_characters": longest,
            "max_exponent_digits": exponent}


def verify(args):
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, "use Python 3.12 -B -I -S")
    hashes = validate_preflight()
    root = V["ARCHIVE"]
    require(digest(read(root / "Manifest.json")) == args.manifest, "unconfirmed manifest")
    require(digest(read(root / "Freeze.json")) == args.freeze, "unconfirmed freeze")
    report = V["evidence"](root, V["LAB"], args.protocol, args.plan)
    report.update(check_marker(root, report))
    report.update(check_numeric_widths(root, report))
    require(hashes == validate_preflight(), "reviewer changed during independent replay")
    require(report["manifest_sha256"] == args.manifest and report["freeze_sha256"] == args.freeze,
            "archive changed during independent replay")
    now = datetime.now(UTC)
    report.update({"checked_utc": now.isoformat(), "reviewer_inputs": hashes,
                   "preflight_sha256": PREFLIGHT, "python": sys.version.split()[0]})
    if args.save:
        target = HERE / ("Verified-" + now.strftime("%Y%m%dT%H%M%SZ") + ".json")
        with target.open("x", encoding="ascii", newline="\n") as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
        print(target.name, digest(read(target)))
    print(json.dumps({k: report[k] for k in ("attempts", "raw_matched", "page_counts", "rows",
                     "missing", "shared_hours", "needs_turnover_review", "manifest_match",
                     "min_start_spacing_ms", "manifest_sha256", "numeric_fields_checked")}, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", nargs="+", help="public replay inputs under the lab")
    parser.add_argument("--plan", default=V["ORIGINAL_PLAN"])
    parser.add_argument("--freeze", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--save", action="store_true")
    verify(parser.parse_args())
