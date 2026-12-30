"""Additional sensitivity only. Preserve the originally frozen replication."""

from fractions import Fraction as F
from pathlib import Path
from io import StringIO
import csv
import sys
from replicate import build, amount


def alternative():
    data = StringIO()
    out = csv.writer(data, lineterminator="\n")
    out.writerow(["cost_x", "usd_per_ils_change_pct", "years", "sale_yield_pct",
                  "net_sale_gain_ils", "tax_after_offset_ils",
                  "end_after_offset_usd", "gain_after_offset_usd"])
    for row in csv.DictReader(StringIO(build())):
        k, d, n = map(int, (row["cost_x"], row["usd_per_ils_change_pct"], row["years"]))
        y = row["sale_yield_pct"]
        fx_left, rate = 1 - F(k, 400), F(k, 1000)
        basis = 140000 * fx_left
        principal = basis / (1 + rate)
        annual = principal / 25
        if n == 3:
            redeemed = principal
        else:
            disc = F(100, 100 + int(y))
            redeemed = disc * (annual + disc * (annual + principal)) * (1 - rate)
        gain = redeemed - basis
        taxable = (n - 1) * annual + max(0, annual + gain)
        paid = taxable * F(15, 100)
        end = (redeemed + n * annual - paid) * F(100 + d, 350) * fx_left
        assert float(end) + .005 >= float(row["end_usd"])
        out.writerow((k, d, n, y, amount(gain), amount(paid), amount(end), amount(end - 40000)))
    return data.getvalue()


if __name__ == "__main__":
    path = Path(__file__).with_name("TaxSensitivity.csv")
    if "--check" in sys.argv:
        assert path.read_text(encoding="utf-8") == alternative()
        print("All 30 fee basis and offset sensitivities reproduced.")
    else:
        path.write_text(alternative(), encoding="utf-8", newline="")
