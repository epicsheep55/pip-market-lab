"""Exercise accounting only. No rates, bill dates or payments were observed."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAYS = 28
RATE = Fraction(4)
FACE = 10_000


def rounded(value, places):
    # Positive terms rounded half-up as decimal strings.
    unit = 10 ** places
    scaled = (2 * value.numerator * unit + value.denominator) // (2 * value.denominator)
    return f"{scaled // unit}.{scaled % unit:0{places}d}"


def funding(capital, charge, unit_discount):
    if type(capital) is not int or capital < 0 or type(charge) is not int or charge <= 0:
        raise ValueError("Use nonnegative cents and a positive charge")
    units = max(0, (capital - charge) // FACE)
    face = units * FACE
    result = dict(budget_cents=capital, fee_each_cents=charge, funded=units>0, face_cents=face,
                  minimum_reserved_cents=FACE+charge, debit_cents=0, idle_cents=capital,
                  gross_discount_cents=None, received_cents=None, net_cents=None,
                  ending_cents=capital, charged_cents=0)
    if units:
        # The face is already integral. Rounding the aggregate debit up is
        # identical to rounding its discount down once, after multiplying.
        discount = int(units * unit_discount)
        debit = face - discount + charge
        idle = capital - debit
        received = face - charge
        ending = idle + received
        if idle < 0 or received < 0 or ending - capital != discount - 2 * charge:
            raise ArithmeticError("Ledger imbalance")
        result.update(debit_cents=debit, idle_cents=idle, gross_discount_cents=discount,
                      received_cents=received, net_cents=ending-capital, ending_cents=ending,
                      charged_cents=2*charge)
    return result


def run():
    receipt = json.loads((HERE/"first/Receipt.json").read_bytes())
    if (receipt["status"] != "unavailable" or receipt["http"] != 503 or receipt["requests"] != 1
            or receipt["plan_sha256"] != sha256((HERE/"Plan.md").read_bytes()).hexdigest()
            or (HERE/"first/Auctions.json").exists()):
        raise ValueError("Unexpected source state")
    price = rounded(100 - RATE * DAYS / 360, 6)
    discount = (100 - Fraction(price)) * 100
    investment = rounded((100 / Fraction(price) - 1) * 36500 / DAYS, 3)
    examples = [funding(capital, fee, discount) for capital in (800,4_000_000) for fee in (100,500)]
    thresholds = []
    for fee in (100,500):
        n = -((-2 * fee * discount.denominator) // discount.numerator)
        thresholds.append(dict(fee_each_cents=fee, minimum_units=n, first_reserve_cents=n*FACE+fee,
                               first_net_cents=int(n*discount)-2*fee,
                               previous_net_cents=int((n-1)*discount)-2*fee,
                               single_net_cents=int(discount)-2*fee))
    return dict(research_only=True, orders=0, study="four_week_auction_unavailable",
                observations=0, dated_purchases=0, historical=None, actual_eligibility=None,
                source={key:receipt[key] for key in ("http","url","requests","headers_utc","status")},
                cash_control=[dict(budget_cents=b, ending_cents=b, gain_cents=0) for b in (800,4_000_000)],
                illustration=dict(fictional=True, unit="USD cents", days=DAYS, discount_pct=rounded(RATE,3),
                                  price_per_100=price, investment_pct=investment, face_unit_cents=FACE,
                                  cases=examples, thresholds=thresholds))


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, allow_nan=False))
