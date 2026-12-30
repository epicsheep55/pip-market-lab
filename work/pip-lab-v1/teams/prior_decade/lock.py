"""Offline evidence receipts. Never overwrite an existing freeze."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, UTC
import hashlib
import json
import sys
import csv

ROOT = Path(__file__).resolve().parent
GROUPS = {"early": range(2005, 2008), "middle": range(2008, 2011), "late": range(2011, 2015)}


def sha(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


def rows(path):
    with (ROOT / path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def check(path):
    receipt = read(path)
    hashes = receipt.get("files") or {receipt["file"]: receipt["sha256"]}
    for entry, expected in hashes.items():
        if sha(entry) != expected.lower():
            raise ValueError(f"Changed after freeze: {entry}")
    return datetime.fromisoformat(receipt["utc"])


def lock(label, files):
    stamp = datetime.now(UTC)
    receipt = {"utc": stamp.isoformat(), "files": {str(f): sha(f) for f in files}}
    with (ROOT / label).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
    print(label, stamp.isoformat(), len(files))


def selection():
    start = check("Freeze.json")
    files = ["Freeze.json", "Format.md", "lock.py"]
    for group, years in GROUPS.items():
        table = f"{group}/Selections.csv"
        receipt = f"{group}/SelectionLock.json"
        record = read(receipt)
        stamp = datetime.fromisoformat(record["utc"])
        if not start <= stamp <= datetime.now(UTC) or record["sha256"].lower() != sha(table):
            raise ValueError(f"Invalid receipt for {group}")
        records = rows(table)
        if [(int(r["signal_year"]), int(r["rank"])) for r in records] != [(y, r) for y in years for r in (1, 2, 3)]:
            raise ValueError(f"Coverage error in {group}")
        for year in years:
            by_year = [r for r in records if int(r["signal_year"]) == year]
            identities = {r["ticker"] for r in by_year}
            if identities != {""} and (len(identities) != 3 or "" in identities):
                raise ValueError(f"Partial membership in {year}")
        files.extend([table, receipt, f"{group}/Search.md"])
    lock("Membership.json", files)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["selection"]:
            selection()
        case ["score"]:
            check("Membership.json")
            files = ["Membership.json", "replay.py", "Index.csv", "Index.md"]
            for group in GROUPS:
                files.extend([f"{group}/Outcomes.csv", f"{group}/Prices.md"])
            lock("ScoreLock.json", files)
        case ["result"]:
            check("ScoreLock.json")
            files = ["ScoreLock.json", "Fresh.csv", "Carry.csv", "Slots.csv", "Bounds.csv",
                     "Summary.json", "tests.py", "Tests.json", "README.md",
                     "independent/Review.md"]
            files.extend(str(p.relative_to(ROOT)).replace(chr(92), "/") for p in sorted((ROOT / "independent").glob("*.py")))
            lock("Receipt.json", files)
        case _:
            raise SystemExit("Usage: lock.py selection | score | result")
