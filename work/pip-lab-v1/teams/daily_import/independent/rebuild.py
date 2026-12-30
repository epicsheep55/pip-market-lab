"""Reconstruct a full-history PIP-233 screen using rational prices, without intake code."""
import calendar
import csv
import hashlib
import io
import json
import sys
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRICES = HERE.parents[2] / "multi_asset" / "Adjusted.csv"
SAVED = HERE.parents[1] / "stock_daily" / "primary" / "Scan.json"
ARCHIVE_SHA = "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
SCAN_SHA = "05c0f05eac675f8056aa215c7ea1c48639b973977aab8d0e0a4582269cb65b3e"
TICKERS = "COST EEM EFA GLD GOOGL IEF IWM JNJ JPM KO NVDA QQQ SPY WMT XLB XLE XLF XLI XLK XLP XLU XLV XLY XOM".split()
SECTORS = "XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()


def check(condition, issue):
    if not condition:
        raise ValueError(issue)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def dates_us(first, last):
    """Independent cross-check for this span, including two exceptional closures."""
    check(date(2014, 12, 31) <= first <= last <= date(2026, 12, 31), "calendar range")
    friday = [403, 325, 414, 330, 419, 410, 402, 415, 407, 329, 418, 403]
    shut = {date(2018, 12, 5), date(2025, 1, 9)}
    cal = calendar.Calendar()
    for y, md in enumerate(friday, 2015):
        shut.add(date(y, md // 100, md % 100))
        for month, day, occurrence in [(1, 0, 2), (2, 0, 2), (5, 0, -1), (9, 0, 0), (11, 3, 3)]:
            shut.add([d for d in cal.itermonthdates(y, month) if d.month == month and d.weekday() == day][occurrence])
        for month, day in [(1, 1), (7, 4), (12, 25)] + ([(6, 19)] if y >= 2022 else []):
            d = date(y, month, day)
            if month == 1 and d.weekday() == 5:
                continue
            shut.add(d + timedelta(days={5: -1, 6: 1}.get(d.weekday(), 0)))
    days = [first + timedelta(days=n) for n in range(1 + (last - first).days)]
    return [d.isoformat() for d in days if d.weekday() < 5 and d not in shut]


def history(data):
    reader = csv.reader(io.StringIO(data.decode("ascii"), newline=""), strict=True)
    check(next(reader) == ["Date", *TICKERS], "unexpected ticker or date order")
    rows = {}
    for row in reader:
        check(len(row) == 25 and row[0] not in rows, "row length or duplicated date")
        prices = dict(zip(TICKERS, map(Fraction, row[1:]), strict=True))
        check(min(prices.values()) > 0, "nonpositive price")
        rows[row[0]] = prices
    expected = dates_us(date.fromisoformat(next(iter(rows))), date.fromisoformat(next(reversed(rows))))
    check(list(rows) == expected, "session list disagrees with local reconstruction")
    return rows


def show(q):
    rounded = round(q * 10**12)
    whole, frac = divmod(abs(rounded), 10**12)
    return ("-" if rounded < 0 else "") + f"{whole}.{frac:012d}"


def reconstruct(rows, end):
    dates = list(rows)
    n = dates.index(end) + 1
    check(n >= 253, "short sample")
    recent = [rows[t] for t in dates[n - 253:n]]
    ref = recent[-1]["SPY"] / recent[-64]["SPY"]
    values, flags, beats, gains = [], {}, 0, 0
    for sym in TICKERS:
        p = [row[sym] for row in recent]
        level = sum(p[53:]) / 200
        flags[sym] = p[252] > level
        ratio = p[252] / p[189]
        if sym != "SPY":
            beats += ratio > ref
            gains += ratio > 1
        vals = {
            "ticker": sym, "missing_reasons": [],
            "close": show(p[252]), "sma_200": show(level), "above_sma_200": flags[sym],
            "excess_63_pp": show(100 * (ratio - ref)),
            "drawdown_252_pct": show(100 * (p[252] / max(p[1:]) - 1)),
        }
        for h in (21, 63, 252):
            vals[f"return_{h}_pct"] = show(100 * (p[252] - p[252 - h]) / p[252 - h])
        values.append(vals)
    counts = {"positive_63": gains, "above_sma_200": sum(flags.values()) - flags["SPY"], "ahead_of_spy_63": beats}
    sectors = {s: flags[s] for s in SECTORS}
    total = sum(sectors.values())
    reasons = []
    if not flags["SPY"]:
        reasons.append("SPY is at or below its 200-session average")
    if total < 5:
        reasons.append("Fewer than five of the nine original sectors lead their 200-session averages")
    return {
        "as_of": end, "first_session": dates[0], "session_count": n,
        "instruments": values,
        "breadth": {k: {"eligible": 23, "matched": v} for k, v in counts.items()},
        "coverage": {"fully_scanned": 24, "symbol_count": 24, "observed_internal_session_gaps": 0,
                     "sessions_needed_for_full_metrics": 0},
        "market": {
            "missing_sectors": [], "sectors_evaluated": 9, "sectors_above_200": total, "required_sectors": 9,
            "status": "cash" if reasons else "matched", "sector_above_200": sectors,
            "spy_above_200": flags["SPY"], "trend_only": flags["SPY"],
            "reasons": reasons or ["SPY and at least five original sectors are above their 200-session averages"],
        }
    }


def compare(expected, observed, *, compact):
    wanted = dict(expected)
    metrics_hash = digest(canonical(wanted["instruments"]))
    if compact:
        wanted["metrics_sha256"] = metrics_hash
        wanted["instruments"] = [{k: v for k, v in row.items() if k not in {"sma_200", "close"}}
                                 for row in expected["instruments"]]
    else:
        check(digest(canonical(observed["instruments"])) == metrics_hash, "instrument digest mismatch")
    for field, value in wanted.items():
        if field == "instruments":
            check(len(observed[field]) == 24, "unexpected number of instruments")
            for left, right in zip(value, observed[field], strict=True):
                check(set(left) == set(right), "instrument fields differ")
                for key, a in left.items():
                    check(canonical(a) == canonical(right[key]), f"mismatch {left['ticker']} {key}")
        else:
            check(canonical(value) == canonical(observed[field]), f"mismatch {field}")
    return {
        "as_of": wanted["as_of"], "session_count": wanted["session_count"], "metrics_sha256": metrics_hash,
        "instrument_fields": sum(len(row) for row in wanted["instruments"]),
        "instruments": 24, "market_coverage_and_breadth_agree": True,
        "full_row_hash_checked": True,
    }


def baseline():
    table = PRICES.read_bytes()
    snapshot = SAVED.read_bytes()
    check(digest(table) == ARCHIVE_SHA and digest(snapshot) == SCAN_SHA, "pinned sources changed")
    rows = history(table)
    check(len(rows) == 2902 and next(iter(rows)) == "2014-12-31" and next(reversed(rows)) == "2026-07-17", "coverage")
    evidence = compare(reconstruct(rows, "2026-07-17"), json.loads(snapshot), compact=False)
    evidence.update(source_sha256=ARCHIVE_SHA, scan_sha256=SCAN_SHA, independent_calendar_agrees=True,
                    scope_sha256=digest((HERE / "Scope.md").read_bytes()),
                    reader_sha256=digest(Path(__file__).read_bytes()))
    return rows, evidence


if __name__ == "__main__":
    check(sys.argv[1:] in ([], ["--record"]), "use --record or no flags")
    encoded = json.dumps(baseline()[1], sort_keys=True, indent=2) + "\n"
    target = HERE / "Baseline.json"
    if sys.argv[1:] and not target.exists():
        with target.open("x", encoding="ascii", newline="\n") as out:
            out.write(encoded)
    if target.exists():
        check(target.read_bytes() == encoded.encode("ascii"), "saved comparison differs")
    print(encoded, end="")
