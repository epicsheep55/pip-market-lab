"""An offline upper bound on time left at read start. Never parses a live log."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys


LAB = Path(__file__).resolve().parents[2]
STUDY = LAB / "progress50/steps/amounts"
RULE = LAB / "progress50/evidence/round29"


def checked(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Historical input changed: " + path.name)
    return data


def main():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.no_site
            and sys.flags.isolated and sys.flags.dont_write_bytecode and len(sys.argv) == 1):
        raise SystemExit("Use Python 3.12 -B -I -S without arguments.")
    checked(RULE / "discovery.py",
            "6aa03c9515c6da5c14274839a19399369657e429110c1f67f81244387e519f22")
    checked(RULE / "calculator/freshness.py",
            "39fe264954c5442e2c229063363abb2d198a2e9575cc2b8b1c96ad625ab3b0d3")
    agreement = json.loads(checked(STUDY / "Agreement.json",
        "1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb"))
    assert agreement["agree"] is True and agreement["study"]["all"]["approved"] == 0
    # Inspect the frozen observer's identity only. Never execute or import it.
    checked(STUDY / "capture.py", agreement["observer"])
    attempt = json.loads(checked(STUDY / "Attempt.json", agreement["attempt"]), parse_float=Decimal)
    rows = json.loads(checked(STUDY / "Rows.json", agreement["projection"]), parse_float=Decimal)
    when = attempt["when"]
    assert attempt["program"] == agreement["observer"] and attempt["end"] <= when
    assert len(rows) == agreement["study"]["all"]["rows"] == 151

    # max(market_at, migration_at) <= scan_at is necessary. Even when the
    # independent market timestamp is absent, scan_at bounds its latest value.
    # Do not synthesize integer-ms clocks from the decimal-second projection.
    bins = {name: [0, 0] for name in
            ("scan_already_old", "migration_already_old", "migration_missing", "time_left_unproved")}
    possible = []
    for i, row in enumerate(rows):
        at, migration = row["at"], row["migration_at"]
        assert row["i"] == i and attempt["start"] <= at < attempt["end"]
        assert row.keys().isdisjoint({"observed_at", "market_ms", "market_at"})
        if at + 90 < when:
            reason = "scan_already_old"
        elif migration is None:
            reason = "migration_missing"
        elif migration + 90 < when:
            reason = "migration_already_old"
        else:
            assert migration <= at
            reason = "time_left_unproved"
            possible.append(dict(i=i, upper_bound_seconds=str(min(at, migration) + 90 - when),
                                 macro_yes=row["macro"], veto=row["veto"]))
        bins[reason][0] += 1
        bins[reason][1] += int(row["principal"] == 500000)
    assert sum(v[0] for v in bins.values()) == len(rows)
    assert sum(v[1] for v in bins.values()) == agreement["study"]["exact50"]["rows"] == 88
    result = dict(read_delay_seconds=str(when - attempt["end"]),
                  columns=["all", "principal_500000"], bounds=bins, remaining=possible)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
