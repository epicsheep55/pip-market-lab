"""Frozen PIP-167 hindsight accounting limits. No strategy or execution simulation."""
from csv import DictReader, DictWriter
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
BEE = HERE.parents[2] / "beebots"
EXPORT = BEE / "beebots-30-days-hourly.csv"
NOTE = BEE / "Evidence.md"
SOURCES = {
    EXPORT: "c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308",
    NOTE: "2ab07e80c96aff846e9e9b97773b544e9123a6dcff8d63c9e53a0d26ce514fe1",
    HERE / "Plan.md": "a072aaa94f4a673278ae88eb885f7ab13bd630bdd5d3dbbb6e15bd1c28a58886",
}
FIRST = datetime.fromisoformat("2026-09-25T17:00Z")
LAST = datetime.fromisoformat("2026-10-25T17:00Z")
HOUR = timedelta(hours=1)
BILL = Fraction("42.35")
TICKS = 216_000  # 100 cents/dollar * 3 accounts * 720 hours


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load():
    for path, digest in SOURCES.items():
        require(sha256(path.read_bytes()).hexdigest() == digest, f"Changed source {path.name}")
    rows = list(DictReader(StringIO(EXPORT.read_text(encoding="utf-8"))))
    times = [datetime.fromisoformat(r["hour_utc"]) for r in rows]
    require(len(times) == 632 and (times[0], times[-1]) == (FIRST, LAST), "Coverage")
    require(all(t.minute == t.second == 0 and t.utcoffset() == timedelta(0) for t in times),
            "Hourly UTC only")
    require(all(a < b for a, b in zip(times, times[1:])), "Duplicate or reversed hour")
    hours = [(t - FIRST) // HOUR for t in times]
    adjacent = [i for i in range(1, len(times)) if times[i] - times[i-1] == HOUR]
    gaps = [(a, b, b-a-1) for a, b in zip(hours, hours[1:]) if b-a > 1]
    require(len(adjacent) == 629 and [g[2] for g in gaps] == [14, 75], "Gap shape")
    return rows, hours, gaps, adjacent


def dollars(number):
    value = Fraction(number)
    exact = Decimal(value.numerator) / Decimal(value.denominator)
    return str(exact.quantize(Decimal("0.000001"), rounding=ROUND_HALF_EVEN))


def ticks(number):
    product = Fraction(number) * TICKS
    require(product.denominator == 1, "Inexact units")
    return product.numerator


def analyze():
    rows, hours, gaps, adjacent = load()
    records = []
    for account in ("total", "breezy", "bizzy", "boozy"):
        stake = 999 if account == "total" else 333
        allocated = BILL if account == "total" else BILL / 3
        marks = [Fraction(r[account + "_usd"]) for r in rows]
        for scope, indices in (("all", range(len(rows))), ("adjacent", adjacent)):
            raw = max(indices, key=marks.__getitem__)
            for model in ("none", "full", "elapsed"):
                ai = [{"none": 0, "full": allocated, "elapsed": allocated * h / 720}[model]
                      for h in hours]
                for extra in (0, 1, 5):
                    profits = [m - stake - cost - extra for m, cost in zip(marks, ai, strict=True)]
                    best = max(indices, key=profits.__getitem__)
                    end_hold = marks[-1] - stake - ai[-1]
                    records.append(dict(
                        account=account, scope=scope, n=len(indices), model=model, extra_usd=extra,
                        cash_usd=stake, first_mark_usd=dollars(marks[0]),
                        raw_peak_utc=rows[raw]["hour_utc"], raw_peak_usd=dollars(marks[raw]),
                        net_at_raw_peak_usd=dollars(profits[raw]),
                        best_utc=rows[best]["hour_utc"], best_hour=hours[best],
                        best_mark_usd=dollars(marks[best]), ai_at_best_usd=dollars(ai[best]),
                        best_profit_vs_cash_usd=dollars(profits[best]),
                        best_balance_usd=dollars(profits[best] + stake),
                        ending_mark_usd=dollars(marks[-1]), ending_hold_profit_usd=dollars(end_hold),
                        ending_exit_profit_usd=dollars(profits[-1]),
                        best_less_hold_usd=dollars(profits[best] - end_hold),
                        best_less_ending_exit_usd=dollars(profits[best] - profits[-1]),
                        ai_at_best_ticks=ticks(ai[best]), best_profit_ticks=ticks(profits[best]),
                        ending_hold_profit_ticks=ticks(end_hold), ending_exit_profit_ticks=ticks(profits[-1]),
                    ))
    require(len(records) == 72, "Unexpected comparison count")
    out = StringIO()
    writer = DictWriter(out, fieldnames=records[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    data = out.getvalue().encode()
    receipt = {
        "run": "PIP-167 / 2026-12-28 UTC / historical account mark limits",
        "authority": "Offline arithmetic only. No transactions observed here.",
        "first": rows[0]["hour_utc"], "last": rows[-1]["hour_utc"],
        "readings": len(rows), "adjacent_eligible": len(adjacent),
        "gaps_elapsed_start_end_and_missing": gaps,
        "elapsed_hours": hours[-1], "cash_comparator_usd": {"total": 999, "per_account": 333},
        "ai_total_usd": "42.35", "ai_per_account_usd_fraction": "847/60",
        "ticks_per_usd": TICKS, "display": "USD to six decimals, nearest ties to even",
        "records": len(records), "comparisons_are_overlapping": True,
        "source_sha256": {p.name: digest for p, digest in SOURCES.items()},
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "bounds_csv_sha256": sha256(data).hexdigest(),
    }
    return {"Bounds.csv": data, "Receipt.json": (json.dumps(receipt, indent=2) + "\n").encode()}


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--record"]), "Expected no arguments or --record")
    outputs = analyze()
    if sys.argv[1:]:
        require(not any((HERE / name).exists() for name in outputs), "Preserve original results")
        for name, content in outputs.items():
            with (HERE / name).open("xb") as stream:
                stream.write(content)
    for name, content in outputs.items():
        require((HERE / name).read_bytes() == content, f"Mismatch {name}")
    print("Verified 72 overlapping cost comparisons with exact rational amounts.")
