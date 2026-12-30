"""PIP-261 independent algebra check. Run with Python 3.12 -B. No network."""

import csv
from fractions import Fraction as F
from io import StringIO
from pathlib import Path
import sys


def amount(q, digits=2):
    return f"{float(q):.{digits}f}"


def compute(scale, change, yield_pc):
    # Use the premium over par, derived by subtracting a par-yield annuity.
    exchange, fx, brokerage = F(7, 2), F(scale, 400), F(scale, 1000)
    coupon, tax = F(1, 25), F(3, 20)
    capital = 40000
    face = capital * exchange * (1 - fx) / (1 + brokerage)
    assert face * (1 + brokerage) == capital * exchange * (1 - fx)
    maturity = yield_pc is None
    years = 3 if maturity else 1
    market = coupon if maturity else F(yield_pc, 100)
    v = 1 / (1 + market)
    premium = face * (coupon - market) * (v + v * v)
    redemption = face + premium
    gross_coupons = years * coupon * face
    fees = 0 if maturity else brokerage * redemption
    taxes = tax * (gross_coupons + max(0, premium))
    usd_per_ils = (1 + F(change, 100)) * (1 - fx) / exchange
    dollars = (redemption - fees + gross_coupons - taxes) * usd_per_ils
    # Sensitivity only. Assume current losses on this bond eligible against its
    # coupon in the same tax year. Keep commissions out of basis as in Plan.md.
    relief = min(gross_coupons, max(0, -premium)) * tax * usd_per_ils
    return (scale, change, years, yield_pc, amount(face), amount(100 * redemption / face, 6),
            amount(taxes), amount(dollars), amount(dollars - capital),
            amount(relief), amount(dollars + relief - capital))


def build():
    data = StringIO()
    out = csv.writer(data, lineterminator="\n")
    out.writerow(["cost_x", "usd_per_ils_change_pct", "years", "sale_yield_pct",
                  "face_ils", "bond_per_100", "tax_ils", "end_usd", "gain_usd",
                  "illustrative_relief_usd", "gain_if_eligible_usd"])
    rows = [compute(scale, change, y) for scale in (1, 2)
            for change in (-10, 0, 10) for y in (3, 4, 5, 6, None)]
    assert len(rows) == 30
    assert all(float(r[7]) < 88000 for r in rows if r[2] == 1)
    assert any(float(r[7]) < 40000 for r in rows if r[2] == 3)
    out.writerows(rows)
    return data.getvalue()


if __name__ == "__main__":
    target = Path(__file__).with_name("Cases.csv")
    if "--check" in sys.argv:
        assert target.read_text(encoding="utf-8") == build()
        print("All 30 independent cases reproduced.")
    else:
        target.write_text(build(), encoding="utf-8", newline="")
