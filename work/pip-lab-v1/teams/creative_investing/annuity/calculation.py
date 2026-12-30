"""Discount the original 40 quarterly royalties and invert to a historical price ceiling."""
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
import hashlib, json, sys

ROOT = Path(__file__).resolve().parent
facts = json.loads((ROOT.parent/"rights"/"Summary.json").read_text(encoding="utf-8"))
lot = facts["terms"]["tv_film"]
gross, price = D(lot["ltm"]), D(lot["price"])
assert facts["modeled_costs"]["base"] == [25, 10, 0.005, 0.25]


def usd(value):
    return float(value.quantize(D(".01"), rounding=ROUND_HALF_UP))


def acquisition(x):
    return (x + max(D(500), x / 100)) * D("1.005") + 25


def calculate(erosion, hurdle):
    decline, net_rate = D(erosion) / 100, D(hurdle) / 100
    def pv(receipts):
        return sum((receipts * (1-decline) ** ((q-1)//4) * D(".745")/4 - 10) /
                   (1 + net_rate) ** (D(q)/4) for q in range(1, 41))
    present = pv(gross)
    ceiling = (present - 25)/D("1.005") - 500
    minimum_receipt = (acquisition(price) - pv(D(0))) / (pv(D(1)) - pv(D(0)))
    assert 0 < ceiling < 50000 and abs(acquisition(ceiling)-present) < D("1e-14")
    assert abs(pv(minimum_receipt) - acquisition(price)) < D("1e-14")
    assert minimum_receipt * (1 - decline)**9 * D(".745")/4 > 10
    # Independent recurrence from the final payment backwards.
    discount = (1+net_rate).sqrt().sqrt()
    value = D(0)
    for y in reversed(range(10)):
        payment = (gross * (1 - decline)**y * D(".745") - 40)/4
        for _ in range(4):
            value = (value + payment)/discount
    assert abs(value-present) < D("1e-14")
    return dict(decline_pct=erosion, net_hurdle_pct=hurdle, pv_receipts=usd(present),
                npv=usd(present-acquisition(price)), zero_npv_price=usd(ceiling),
                gap_to_auction_price=usd(ceiling-price), break_even_first_gross=usd(minimum_receipt))


data = dict(initial_annual_gross=float(gross), price=float(price), all_in=usd(acquisition(price)),
            checks="Independent reverse recurrence and reconstructed thresholds",
            assumptions="No residual value. 40 end-of-quarter receipts.",
            inputs={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in
                    ["Scope.md","calculation.py","../rights/Summary.json"]},
            test=[calculate(d,h) for d in (0,5,10) for h in (0,4,8)])
assert data["test"][0]["npv"] == 1826.80
result = json.dumps(data, indent=2)+"\n"
out = ROOT/"Summary.json"
if "--check" in sys.argv:
    assert out.read_text(encoding="utf-8") == result
else:
    out.write_text(result, encoding="utf-8", newline="\n")
print(result)
