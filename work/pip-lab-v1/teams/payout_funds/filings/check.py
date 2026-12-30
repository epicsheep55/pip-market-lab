"""Reconcile the local PIP-284 filing observations. No network, files or trades created."""
import csv
from datetime import date, timedelta
from decimal import Decimal as D
from math import prod
from pathlib import Path


FOLDER = Path(__file__).resolve().parent
TICKERS = ("MSTY", "NVDY", "YMAX")
ENDS = ("2024-10-31", "2025-10-31", "2026-04-30")
MONTHS = ("2025-11-30", "2025-12-31", "2026-01-31",
          "2026-02-28", "2026-03-31", "2026-04-30")
FIRST = {"MSTY": "2024-02-21", "NVDY": "2023-11-01", "YMAX": "2024-01-16"}
LEVELS = {"MSTY": (32649, 30256), "NVDY": (30485, 40836), "YMAX": (12557, 14667)}
CALENDAR = {"MSTY": D("-41.77"), "NVDY": D("27.91"), "YMAX": D("6.43")}
HALF_STEP = D("0.005")


def read_csv(name):
    with (FOLDER / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def compounded(values, rate_delta=D(0), ratio=D(1)):
    return (ratio * prod(1 + (r + rate_delta) / 100 for r in values) - 1) * 100


def verify():
    fiscal = read_csv("highlights.csv")
    monthly = read_csv("returns.csv")
    notes = (FOLDER / "Sources.md").read_text(encoding="utf-8").splitlines()
    rows = [[c.strip() for c in line.strip("|").split("|")]
            for line in notes if line.startswith("| ")]
    detail = {(r[0], r[1]): r[2:] for r in rows if len(r) == 9 and r[0] in TICKERS}
    nport = {r[0]: (r[1].split()[0], list(map(D, r[4:])))
             for r in rows if len(r) == 7 and r[1].split()[0] in TICKERS}
    assert len(fiscal) == len(detail) == 9 and len(monthly) == 18 and len(nport) == 6
    for ticker in TICKERS:
        series = [row for row in fiscal if row["ticker"] == ticker]
        assert tuple(row["end"] for row in series) == ENDS
        assert series[0]["start"] == FIRST[ticker]
        assert [row["source"] for row in series] == ["A", "A", "S"]
        for earlier, later in zip(series, series[1:]):
            assert date.fromisoformat(earlier["end"]) + timedelta(days=1) == date.fromisoformat(later["start"])
            assert earlier["closing"] == later["opening"]
        for row in series:
            key = ticker, row["end"]
            assert row["basis"] == ("post_2025-12-05_1_for_5" if ticker == "MSTY" else "original")
            income, gain, inc_paid, gain_paid, roc, paid, credit = (
                D(0) if value == "<0.005" else D(value) for value in detail[key])
            assert D(row["paid"]) == paid and D(row["roc"]) == roc
            rounded_gap = D("0.01") if key == ("MSTY", "2025-10-31") else D(0)
            assert paid - inc_paid - gain_paid - roc == rounded_gap
            assert D(row["closing"]) - (D(row["opening"]) + income + gain + credit - paid) == rounded_gap
        points = [row for row in monthly if row["ticker"] == ticker]
        assert tuple(row["date"] for row in points) == MONTHS
        returns = [D(p["total_return_pct"]) for p in points]
        for i in (0, 3):
            code = points[i]["source"]
            assert all(p["source"] == code for p in points[i:i+3])
            assert nport[code] == (ticker, returns[i:i+3])

        december, october = map(D, LEVELS[ticker])
        annual = compounded(returns[:2], ratio=october / december)
        backwards = compounded(returns[1:3], ratio=october / december)
        assert abs(annual - CALENDAR[ticker]) < abs(backwards - CALENDAR[ticker])
        interim = D(series[-1]["total_return_pct"])
        low, high = -HALF_STEP, HALF_STEP
        half_range = [compounded(returns, r) for r in (low, high)]
        annual_range = [compounded(returns[:2], r, (october + 100*r) / (december - 100*r))
                        for r in (low, high)]
        for (lo, hi), reported in ((annual_range, CALENDAR[ticker]), (half_range, interim)):
            overlap = (lo <= reported + HALF_STEP and hi >= reported - HALF_STEP)
            assert overlap == (ticker == "YMAX")
        print(f"{ticker}  2025 {annual:.4f}% ({annual_range[0]:.4f} to {annual_range[1]:.4f})"
              f" vs {CALENDAR[ticker]}%, reversed {backwards:.4f}%")
        print(f"      Nov-Apr {compounded(returns):.4f}% ({half_range[0]:.4f} to {half_range[1]:.4f})"
              f" vs {interim}%")
    print("Verified 9 fiscal and 18 monthly records, including the stated discrepancies.")


if __name__ == "__main__":
    verify()
