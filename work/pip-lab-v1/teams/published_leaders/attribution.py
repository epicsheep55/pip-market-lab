"""After-results dollar decomposition, no additions to the published rosters."""
import csv
import hashlib
import io
import json
import sys
from decimal import Decimal as D, ROUND_CEILING, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent
getcontext().prec = 45
START, PACE = D(40000), D(48000)


def rows(source):
    with (ROOT / source).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def factors(row):
    half = D(row["precision"]) / 2
    if row["method"] == "annual":
        return 1 + D(row["percent"]) / 100, 1 + (D(row["percent"]) + half) / 100
    lo, hi = D(row["start"]), D(row["end"])
    return hi / lo, (hi + half) / (lo - half)


def path(stock_rows, year):
    positions = [r for r in stock_rows if int(r["signal_year"]) + 1 == year]
    assert len(positions) == 5
    if any(r["method"] == "missing" for r in positions):
        return None
    return {r["ticker"]: factors(r) for r in positions}


def run():
    lock = json.loads((ROOT / "AttributionLock.json").read_text(encoding="utf-8-sig"))
    for key, filename in (("plan", "Attribution.md"), ("prior", "Receipt.json")):
        assert lock[key].lower() == hashlib.sha256((ROOT / filename).read_bytes()).hexdigest()
    raw = [row for scope in ("early", "middle", "recent") for row in rows(scope + "/Outcomes.csv")]
    results = io.StringIO(newline="")
    w = csv.writer(results, lineterminator="\n")
    w.writerow(["year", "cost", "opening", "gain", "top", "top_net_gain", "gain_without_top_this_year",
                "fresh_no_charges", "fresh_no_charges_high", "opening_needed_for_48000"])
    for row in rows("Carry.csv"):
        y, cost = int(row["year"]), row["cost"]
        rate = {"standard": D(".0005"), "higher": D(".002")}[cost]
        positions = path(raw, y)
        if positions is None:
            assert not row["basket"]
            w.writerow([y, cost] + [""] * 8)
            continue
        before, after = D(row["open"]), D(row["basket"])
        c = (1 - rate) / (1 + rate)
        average = sum(v[0] for v in positions.values()) / 5
        high = sum(v[1] for v in positions.values()) / 5
        a = c * average
        change = lambda b: (a - 1) * b - 5 * (a + 1)
        gain = change(before)
        assert abs(before + gain - after) < D("0.000003")
        assert abs(gain - D(row["annual_gain"])) < D("0.000003")
        best = min(positions, key=lambda t: (-positions[t][0], t))
        assert best == row["omitted"]
        fifth = before / 5
        top = (fifth - 1) * c * positions[best][0] - 1 - fifth
        rest = sum((fifth - 1) * c * positions[t][0] - 1 - fifth for t in positions if t != best)
        assert abs(gain - top - rest) < D("1e-25")
        needed = ""
        if a > 1:
            cutoff = (PACE + 5 * (a + 1)) / (a - 1)
            needed = cutoff.quantize(D(".01"), rounding=ROUND_CEILING)
            assert change(needed - D(".01")) < PACE <= change(needed)
        else:
            assert a <= 1 and change(before) < 0
        w.writerow([y, cost, before, row["annual_gain"], best, f"{top:.6f}", f"{rest:.6f}",
                    f"{START * average:.6f}", f"{START * high:.6f}", needed])
    data = results.getvalue().encode()
    result = ROOT / "Attribution.csv"
    if not result.exists():
        with result.open("xb") as stream:
            stream.write(data)
    assert result.read_bytes() == data
    print("Checked isolated top holdings, no-charge values and capital thresholds.")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use unoptimized Python 3.12")
    run()
