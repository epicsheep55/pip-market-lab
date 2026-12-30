"""PIP-118. Check the price ceiling and gas capacity only. No simulated trades."""

import csv
import gzip
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal, ROUND_DOWN
from pathlib import Path


def reserve_count(fee: int) -> int:
    # N-th opening must leave 1,150,000 native lamports after its entry fee.
    return (10_000_000 - 1_150_000 - fee) // (2 * fee) + 1


def first_opening(marks: list, first_price: Decimal, step: int) -> dict:
    native = Decimal("0.010")
    original_cash = (8 - first_price * native).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    end = datetime(2026, 12, 25, tzinfo=UTC).timestamp()
    first = None
    possible = 0
    for when, mark in marks:
        if when.hour % step or when.timestamp() + 13 * 3600 >= end:
            continue
        if first is None:
            if Decimal("0.40") + Decimal("0.00505") * mark > (original_cash + native * mark) / 10:
                continue
            first = when.isoformat()
        possible += 1
    return {"first_utc": first, "maximum_after_including_first": possible}


def coverage() -> dict:
    tape = Path(__file__).resolve().parents[1] / "tape"
    file = tape / "output" / "SOLUSDC.csv.gz"
    digest = hashlib.sha256(file.read_bytes()).hexdigest()
    audit = json.loads((tape / "audit" / "report.json").read_text(encoding="utf-8"))
    assert audit["status"] == "passed"
    assert digest == audit["symbols"]["SOLUSDC"]["sha256_gzip"]
    assert digest == "921b629edee13fe4470fef5da626c59c1edeb6e68a381caa6aa48fb9f216a953"
    start = int(datetime(2024, 10, 1, tzinfo=UTC).timestamp())
    marks = []
    with gzip.open(file, "rt", encoding="ascii", newline="") as f:
        for count, row in enumerate(csv.DictReader(f), start=1):
            assert int(row["t"]) == start + (count - 1) * 3600
            if count == 1:
                first_price = Decimal(row["o"])
                assert 0 < first_price < 800
            mark = Decimal(row["c"])
            assert mark > 0
            if 101 * mark <= 8000:
                marks.append((datetime.fromtimestamp(start + count * 3600, UTC), mark))
    assert count == audit["symbols"]["SOLUSDC"]["hourly_rows_matched"] == 19_560
    eligible = [d for d, _ in marks]
    scheduled = [d for d in eligible if d.hour % 6 == 0]
    return {
        "scope": "Necessary ceiling only. No sizing, selection, pricing of trades or profit.",
        "sha256": digest,
        "all_hourly_closes": count,
        "under_ceiling_hourly": len(eligible),
        "utc_dates": len({d.date() for d in eligible}),
        "first_utc": eligible[0].isoformat() if eligible else None,
        "last_utc": eligible[-1].isoformat() if eligible else None,
        "monthly_hourly_counts": Counter(d.strftime("%Y-%m") for d in eligible),
        "all_six_hour_closes": count // 6,
        "under_ceiling_six_hour": len(scheduled),
        "monthly_six_hour_counts": Counter(d.strftime("%Y-%m") for d in scheduled),
        "first_archived_open": str(first_price),
        "first_opening_upper_bound_by_grid_hours": {
            str(step): first_opening(marks, first_price, step) for step in (1, 6)
        },
        "gas_only_ceiling_with_1150000_after_entry": {str(f): reserve_count(f) for f in (21_000, 50_000)},
        "gas_only_ceiling_with_1200000_before_entry": {
            str(f): 1 + (10_000_000 - 1_200_000) // (2 * f) for f in (21_000, 50_000)
        },
    }


if __name__ == "__main__":
    print(json.dumps(coverage(), indent=2))
