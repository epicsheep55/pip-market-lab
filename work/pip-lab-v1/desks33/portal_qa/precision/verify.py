"""Read-only portal satellite expected values. Python 3.12 -B -I -S verify.py [folder]."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
DRAFT = HERE.parents[1] / "operator/portal/draft"
FROZEN = HERE.parents[2] / "news33/visual/release"
PINS = {
    "Stocks": "1907120c35e99aaa3e22f1f6a83ca5e2b635cd56285f3a65dffda6399b900386",
    "Holdings": "c73f637a7cac0a599c2dbb9dd2ccd74abbeb0d2106a269af2e55302bd9ff4280",
    "Participation": "8a7d83910701b153d4ab55fda20f8eb23a76697d44279b625b73715ae11bfcb8",
}


def pages(folder, name):
    original = (FROZEN / f"{name}.html").read_bytes()
    assert sha256(original).hexdigest() == PINS[name], f"Baseline changed for {name}"
    return original.decode("utf8"), (Path(folder) / f"{name}.html").read_text(encoding="utf-8-sig")


def packet(folder, name):
    original, draft = pages(folder, name)
    def extract(text):
        part, = re.findall(r'<script id="(?:snapshot|packet)" type="application/json">(.*?)</script>', text, re.S)
        return part
    assert extract(original) == extract(draft), f"Embedded {name} data changed"
    return json.loads(extract(draft))


def stock_counts(rows):
    groups = Counter()
    for row in rows:
        kind = row["price_kind"]
        category = {"close": "market", "reference": "other", "none": "unpriced"}[kind]
        assert row["group"] == category
        if category == "market":
            assert row["asof"] == "2026-12-30" and row["country"] == "TW" and row["currency"] == "TWD"
        if category == "other":
            assert row["price_source"] == "sec_ftd" and row["currency"] == "USD" and row["asof"] < "2026-12-01"
        if category == "unpriced":
            assert row["price"] is None
        groups[category] += 1
    return len(rows), groups["market"], groups["other"], groups["unpriced"]


def stock_checks(data):
    rows = data["rows"]
    il = [r for r in rows if r["country"] == "IL"]
    us = [r for r in rows if r["country"] == "US"]
    measured = [r for r in us if r["kind"] == "common" and r["revenue_usd"] is not None]
    under = [r for r in measured if D(r["revenue_usd"]) < D(100_000_000)]
    small = [r for r in under if r["sector"] == "Manufacturing"]
    banks = [r for r in il if "bank" in r["name"].lower()]
    known = [r for r in rows if r["volume"] is not None]
    cases = {"all": rows, "IL": il, "IL bank": banks, "US": us, "measured": measured,
             "under": under, "manufacturing_under": small, "volume_present": known}
    result = {k: stock_counts(v) for k, v in cases.items()}
    assert result == dict(all=(11624, 1368, 3517, 6739), IL=(537, 0, 0, 537),
                          US=(8852, 0, 3517, 5335), measured=(62, 0, 44, 18),
                          under=(23, 0, 15, 8), manufacturing_under=(12, 0, 8, 4),
                          volume_present=(1386, 1368, 0, 18), **{"IL bank": (7, 0, 0, 7)})
    assert {r["symbol"] for r in small} == set("ALMU FKWL FLUX FOXX IBIO INBS ISPR NEOV PDEX PLUR POCI PTN".split())
    assert all(r["revenue_period"] == "2026-06-30" and r["volume"] is None for r in small)
    assert {r["symbol"] for r in small if not r["price"]} == {"FLUX", "FOXX", "IBIO", "POCI"}
    assert all(r["country"] == "TW" for r in known) and len({r["issuer_id"] for r in measured}) == 61
    assert sum(r["asof"] is None for r in rows) == 6701
    return result


def holding_checks(data):
    rows = data["rows"]
    assert len(rows) == len({r[0] for r in rows}) == 9815
    assert {k: f["asof"] for k, f in data["funds"].items()} == dict(
        VT="2026-07-31", ACWI="2026-07-31", EIS="2026-08-31", ISRA="2026-09-30")
    places = [(set(o[2] for o in obs), gap) for _, obs, gap in rows]
    results = dict(all=len(rows), IL=sum("IL" in codes for codes, _ in places),
                   US=sum("US" in codes for codes, _ in places),
                   both=sum(g is not None for _, g in places),
                   zero_gap=sum(g is not None and D(g) == 0 for _, g in places),
                   both_IL=sum(g is not None and "IL" in c for c, g in places),
                   disputes=sum(len(c) > 1 for c, _ in places))
    assert results == dict(all=9815, IL=129, US=1615, both=2063, zero_gap=1358, both_IL=14, disputes=205)
    for code, amounts, gap in (
        ("IL0002810146", {"VT": "5.110062", "ACWI": "5.110062", "EIS": "5.705229", "ISRA": "5.020000"}, "0.0003"),
        ("US0378331005", {"VT": "308.910000", "ACWI": "308.910000"}, "0.0000"),
        ("US67066G1040", {"VT": "200.750000", "ACWI": "200.750000"}, "0.0000"),
        ("IL0006290147", {"VT": "35.579236", "ISRA": "39.600000"}, None)):
        hits = [(obs, g) for isin, obs, g in rows if code.lower() in
                (isin + " " + " ".join(o[1] for o in obs)).lower()]
        (found, difference), = hits
        assert {r[0]: r[4] for r in found} == amounts and difference == gap
    return results


def controls(html):
    values = dict(re.findall(r'<input id="(\w+)"[^>]*? value="([^"]*)"', html))
    for field in ("delay", "stop"):
        options, = re.findall(fr'<select id="{field}">(.*?)</select>', html)
        pairs = re.findall(r'<option value="([^"]+)"( selected)?>', options)
        assert [key for key, _ in pairs] == ["0" if field == "delay" else "none"] + [str(n) for n in range(1, 13)]
        values[field] = next((key for key, selected in pairs if selected), pairs[0][0])
    return values


def payment(values, **changes):
    """Exact hypothetical cash for twelve monthly periods, before any display rounding."""
    p = values | changes
    delay, stop = int(p["delay"]), 13 if p["stop"] == "none" else int(p["stop"])
    each = D(p["sales"]) * D(p["pool"]) * D(p["share"]) / 10000
    outlay = D(p["principal"]) * (1 + D(p["entry"]) / 100)
    net_rate = 1 - D(p["collect"]) / 100
    totals = [min(D(p["cap"]), each * max(0, min(t, stop - 1) - delay)) * net_rate for t in range(13)]
    count = sum(y > x for x, y in zip(totals, totals[1:]))
    even = next((i for i, amt in enumerate(totals) if amt >= outlay), None)
    return count, str(totals[-1]), str(totals[-1] - outlay), even


def calculator_checks(folder):
    before, current = pages(folder, "Participation")
    original = controls(before)
    assert original == controls(current) == dict(sales="300", pool="10", share="20", principal="50",
                    cap="65", entry="1", collect="2", delay="2", stop="none")
    # Preserve the calculator and its input bindings while allowing independent navigation changes.
    for part in ("math", "view"):
        pattern = fr'<script id="{part}">(.*?)</script>'
        baseline, = re.findall(pattern, before, re.S)
        observed, = re.findall(pattern, current, re.S)
        assert baseline == observed, f"Calculator {part} changed"
    result = dict(default=payment(original), stopped=payment(original, stop="1"),
                  three_month_delay=payment(original, delay="3"),
                  stop_five=payment(original, delay="2", stop="5"),
                  no_delay=payment(original, delay="0"), deferred=payment(original, delay="12"))
    assert result == dict(default=(10, "58.80", "8.30", 11), stopped=(0, "0.00", "-50.50", None),
                          three_month_delay=(9, "52.92", "2.42", 12), stop_five=(2, "11.76", "-38.74", None),
                          no_delay=(11, "63.70", "13.20", 9), deferred=(0, "0.00", "-50.50", None))
    return result


def run(folder: Path):
    return {"stocks": stock_checks(packet(folder, "Stocks")),
            "holdings": holding_checks(packet(folder, "Holdings")),
            "participation": calculator_checks(folder)}


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]) if len(sys.argv) == 2 else DRAFT), indent=2))
