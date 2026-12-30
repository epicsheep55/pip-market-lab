"""PIP-261. Offline, deterministic hypothetical shekel bond. Python 3.12 -B."""
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from hashlib import sha256
from pathlib import Path
import csv
import json

getcontext().prec = 36
ROOT = Path(__file__).resolve().parent
USD = D(40000)
ILS = D("3.50")
TAX = D(".15")
COUPON = D(".04")


def fmt(x, precision=2):
    return str(x.quantize(D(1).scaleb(-precision), rounding=ROUND_HALF_UP))


def value(cost_x, yield_pct, fx_pct):
    maturity = yield_pct is None
    years = 3 if maturity else 1
    fx_fee = D(".0025") * cost_x
    brokerage = D(".001") * cost_x
    face = USD * ILS * (1 - fx_fee) / (1 + brokerage)
    coupon = face * COUPON
    if maturity:
        bond = face
        sale_fee = D(0)
    else:
        discount = 1 / (1 + D(yield_pct) / 100)
        bond = coupon * discount + (face + coupon) * discount ** 2
        sale_fee = bond * brokerage
    bid = (1 + D(fx_pct) / 100) / ILS * (1 - fx_fee)
    gain = bond - face
    interest_tax = TAX * coupon * years
    gains_tax = TAX * max(gain, D(0))
    proceeds = bond - sale_fee + coupon * years
    cash = (proceeds - interest_tax - gains_tax) * bid
    # Additional conditional rule in TaxSensitivity.md, separate from Plan.md.
    eligible_gain = gain - face * brokerage - sale_fee
    eligible_tax = TAX * ((years - 1) * coupon + max(D(0), coupon + eligible_gain))
    alternate = (proceeds - eligible_tax) * bid
    assert abs(face * (1 + brokerage) - USD * ILS * (1 - fx_fee)) < D("1e-25")
    assert alternate >= cash - D("1e-25")
    if maturity or yield_pct == 4:
        assert abs(gain) < D("1e-25")
    return dict(cost_x=cost_x, years=years, sale_yield_pct=yield_pct,
                usd_per_ils_change_pct=fx_pct, face_ils=fmt(face), buy_fee_ils=fmt(face * brokerage),
                gross_coupon_ils_per_year=fmt(coupon), price_per_100=fmt(100 * bond / face, 6),
                bond_proceeds_gross_ils=fmt(bond), sale_fee_ils=fmt(sale_fee),
                coupon_tax_ils=fmt(interest_tax), capital_tax_ils=fmt(gains_tax),
                before_tax_usd_after_charges=fmt(proceeds * bid), end_usd=fmt(cash),
                gain_usd=fmt(cash - USD), alternative_tax_end_usd=fmt(alternate),
                alternative_tax_gain_usd=fmt(alternate - USD))


def main():
    cases = [value(m, y, f) for m in (1, 2) for y in (3, 4, 5, 6, None) for f in (-10, 0, 10)]
    assert len(cases) == 30
    with (ROOT / "Cases.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=cases[0].keys())
        writer.writeheader()
        writer.writerows(cases)
    base = value(1, 4, 0)
    digest = lambda name: sha256((ROOT / name).read_bytes()).hexdigest()
    summary = {
        "id": "PIP-261", "as_of_utc": "2026-12-29", "lead": "il_bonds",
        "critic": "il_bonds/critic", "kind": "synthetic sensitivity, no trade history",
        "decision": "Neither a $4,000 monthly income case nor a protected USD floor.",
        "usd_start": 40000, "year1_usd_goal": 88000, "usd_cash_control": 40000,
        "assumed_coupon_pct": 4, "coupon_dates_in_first_12_months": [12],
        "year1_end_usd_at_unchanged_fx_by_yield_pct": {
            str(y): float(value(1, y, 0)["end_usd"]) for y in (3, 4, 5, 6)},
        "year1_net_gain_usd_at_unchanged_yield_fx": float(base["gain_usd"]),
        "year1_average_usd_per_month_not_distribution": float(fmt(D(base["gain_usd"]) / 12)),
        "year1_end_usd_doubled_costs_unchanged_yield_fx": float(value(2, 4, 0)["end_usd"]),
        "year1_end_usd_6pct_yield_alternative_tax_unchanged_fx": float(value(1, 6, 0)["alternative_tax_end_usd"]),
        "year3_end_usd_by_usd_per_ils_change_pct": {
            str(f): float(value(1, None, f)["end_usd"]) for f in (-10, 0, 10)},
        "scenarios": len(cases), "executable_roundtrips": 0, "confirmed_trades": 0,
        "usd8": "Below the observed TASE continuous trading minimum for the cited series. Other access unknown.",
        "next": "Verify actual bid, ask, size, settlement, issuer, fees, tax and FX for one specified instrument.",
        "files_sha256": {n: digest(n) for n in ("Plan.md", "TaxSensitivity.md", "bond.py", "Cases.csv")}
    }
    (ROOT / "Summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
