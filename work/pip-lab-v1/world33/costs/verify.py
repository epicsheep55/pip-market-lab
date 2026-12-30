"""PIP-525. Offline only. Run python -B -I -S world33/costs/verify.py."""
from datetime import date, timedelta
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

ROOT = Path(__file__).resolve().parent


def load(name):
    return run_path(str(ROOT / name))


def digest(name):
    return sha256((ROOT / name).read_bytes()).hexdigest()


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def build():
    mod = load("fx.py")
    compare, parse = mod["compare"], mod["parse_ecb"]
    raw = (ROOT / "first/ecb.xml").read_bytes()
    receipt = read("first/Receipt.json")
    assert digest("Plan.md") == "def0166a8ec14ba779d6fadb1957b95cb56f37712175c2b0077f16c5fc486f3b"
    assert digest("first/Receipt.json") == "ab1a4029dabaffef2b4e26143a87cd4ba3b4b77f1bc10014102108dc2807e160"
    assert digest("first/Rates.json") == "076c0f03937ce068e8b1521ce3207be804a23f0d07f95d99547a1d613ef456cd"
    assert receipt["http"] == 200 and receipt["bytes"] == len(raw) == 68416
    assert digest("first/ecb.xml") == receipt["sha256"]
    rows = parse(raw)
    assert rows == read("first/Rates.json")
    independent = load("reversal/independent.py")["check_xml"]
    assert independent(raw, rows) == 63
    for invalid in (rows[1:], rows + rows[:1], [dict(rows[0], date="2026-12-25")] + rows[1:],
                    [dict(rows[0], ils_per_eur=rows[0]["usd_per_eur"],
                          usd_per_eur=rows[0]["ils_per_eur"])] + rows[1:]):
        try:
            independent(raw, invalid)
        except ValueError:
            continue
        raise AssertionError("tampered source fields accepted")
    dated = {row["date"]: F(row["usd_per_eur"]) / F(row["ils_per_eur"]) for row in rows}
    stamp = sorted(dated)
    assert len(stamp) == len(rows) == 63
    a, b = map(date.fromisoformat, [stamp[0], stamp[-1]])
    missing = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)
               if (a + timedelta(days=i)).isoformat() not in dated]
    assert len(missing) == 27
    assert [d for d in missing if date.fromisoformat(d).weekday() < 5] == ["2026-12-25"]
    # No security prices or broker expenses observed. Instrument marks are fictional.
    one = lambda d: dict(date=d, price="100")
    view = compare(rows, one(stamp[0]), one(stamp[-1]), 1, "agorot")
    assert view["status"] == "hold" and view["gross_delta_local"] == 0
    assert view["gross_return_usd"] == -F(2783809, 35931225)
    assert view["gross_delta_usd"] == view["fx_effect_usd"] == -F(2783809, 110140008)
    assert view["net_usd"] is view["costs_usd"] is view["actual_profit"] is None
    zero = dict(fixed_local="0", pct_local="0", fixed_usd="0", pct_fx="0")
    for gap in missing:
        for x, y in ((stamp[0], gap), (gap, stamp[-1])):
            held = compare(rows, one(x), one(y), 1, "agorot", zero, zero)
            assert held["status"] == "hold" and held["net_usd"] is held["gross_delta_usd"] is None
            assert held["gross_delta_local"] == 0 and held["net_local"] == 0
    fees = dict(fixed_local="0.02", pct_local="1.25", fixed_usd="0.03", pct_fx="0.2")
    for x, y in zip(stamp, stamp[1:]):
        audit = compare(rows, one(x), dict(date=y, price="125.5"), 3, "agorot", fees, fees)
        debit = (F(3) * F(81, 80) + F(1, 50)) * dated[x] * F(501, 500) + F(3, 100)
        cash = (F(753, 200) * F(79, 80) - F(1, 50)) * dated[y] * F(499, 500) - F(3, 100)
        assert audit["debit_usd"] == debit and audit["recovery_usd"] == cash
        assert audit["net_usd"] == cash - debit
        assert audit["net_return_usd"] == (cash - debit) / debit
        assert audit["price_effect_usd"] == F(153, 200) * dated[x]
        assert audit["net_usd"] == audit["gross_delta_usd"] - audit["costs_usd"]
        assert audit["gross_delta_usd"] == audit["price_effect_usd"] + audit["fx_effect_usd"]
        assert audit["costs_usd"] == audit["local_fees_usd"] + audit["fx_fees_usd"]
        assert audit["actual_profit"] is None and audit["actual_costs"] is None and not audit["executed"]
    g = dict(zero, pct_local="0.25", fixed_local="1")
    direct = compare([], one(stamp[0]), one(stamp[-1]), 1, "USD", g, g)
    assert direct["net_usd"] == -F(5, 2) and direct["fx_effect_usd"] == direct["fx_fees_usd"] == 0
    zero_sale = compare(rows, one(stamp[0]), one(stamp[-1]), 1, "agorot", zero, dict(zero, fixed_local="1"))
    assert zero_sale["recovery_usd"] == 0 and zero_sale["net_return_usd"] == -1
    short = compare(rows, one(stamp[0]), one(stamp[-1]), 1, "agorot", zero, dict(zero, fixed_local="1.01"))
    assert short["status"] == "hold" and short["net_usd"] is None
    assert "exit.unmodeled_shortfall" in short["missing"]
    reversal = load("reversal/proof.py")["check"](compare)
    critic = load("critic/proof.py")["check"](compare, parse)
    assert (reversal, critic) == (8, 194)
    return dict(source="European Central Bank", terms=receipt["terms"],
                url=receipt["url"], request_started_utc=receipt["retrieved_utc"],
                sha256=receipt["sha256"], earliest=stamp[0], latest=stamp[-1],
                calendar_days=(b - a).days + 1, exact_dual_currency_dates=len(rows),
                missing_calendar_dates=missing, missing_single_leg_dates=[],
                derived_by="Researcher computes USD per ILS as same-day USD/EUR divided by ILS/EUR",
                hypothetical_constant_ils=dict(shares=1, mark_agorot="100", price_observed=False,
                    exact_fractions={k: str(view[k]) if view[k] is not None else None for k in
                     ("entry_gross_usd", "exit_gross_usd", "gross_return_usd", "gross_delta_usd",
                      "price_effect_usd", "fx_effect_usd", "costs_usd", "net_usd")}),
                checks=dict(independent_dates=len(rows), tamper_controls=4,
                            fictional_fee_intervals=len(stamp)-1, missing_day_tests=2*len(missing),
                            usd_and_sale_boundaries=3, independent_examples=reversal, adversarial_cases=critic),
                actual_fees=None, executable_fx=None, trades=0)


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    release = read("Release.json")
    for path, expected in release["files"].items():
        assert digest(path) == expected, path
    assert len(read("Owners.json")) == 3
    for owner in read("Owners.json"):
        assert owner["file"] in release["files"]
    report = build()
    assert report == read("Result.json")
    print(json.dumps({"ok": True, "dates": report["exact_dual_currency_dates"],
                      "checks": report["checks"], "trades": report["trades"]}))
