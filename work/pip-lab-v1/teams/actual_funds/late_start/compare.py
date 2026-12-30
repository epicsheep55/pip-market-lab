"""Post-results extension using the same manually transcribed input as study.py."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from study import D, NAMES, FEES, PRINCIPAL, PAY, digest, encode, factors, multiplier, money, enter, sell, json, prod


def late(row, fee):
    capital = enter(PRINCIPAL, fee) * prod(factors(row["annual"], 10))
    months = factors(row["months"], 6)
    half = multiplier(row["half"]) if row["half"] is not None else prod(months)
    fixed, rate = fee
    before = sell(capital, fee)
    bills = min(12, max(0, int((before - PRINCIPAL - fixed) // PAY)))
    cash = PAY * bills
    sold = (cash + fixed) / (1 - rate) if bills else D(0)
    exposure = capital - sold
    assert not bills or sell(exposure, fee) >= PRINCIPAL
    paid = min(bills, 6) * PAY
    reserve = cash - paid
    total = sell(exposure * half, fee) + reserve
    monthly = [sell(exposure * prod(months[:i]), fee) + cash - min(i, bills) * PAY for i in range(1, 7)]
    shadow = sell(capital * half, fee)
    drag = shadow - total - paid
    assert abs(drag - (sold * (1 - rate) * (half - 1) + (fixed if bills else 0))) < D("1e-20")
    return dict(before=money(before), funded=bills, paid_through_june=money(paid),
                cash_left=money(reserve), total=money(total), change=money(total - before),
                investment_gain=money(total + paid - before), foregone_plus_charge=money(drag),
                below_december_months=sum(v < before for v in monthly), low_month=monthly.index(min(monthly)) + 1,
                low=money(min(monthly)), monthly_reconciliation=money(monthly[-1] - total))


if __name__ == "__main__":
    inputs = json.load(sys.stdin, parse_int=D, parse_float=D)
    file = Path(__file__).resolve()
    saved = json.loads((ROOT / "Results.json").read_text(encoding="utf-8"))
    assert digest(encode(inputs)) == saved["hashes"]["data"]
    assert digest((ROOT / "study.py").read_bytes()) == saved["hashes"]["model"]
    report = {label: {name: late(inputs[name], fee) for name in NAMES} for label, fee in FEES.items()}
    report["idle"] = dict(funded=0, paid_through_june=0, total=40000)
    report["source"] = dict(study_input=saved["hashes"]["data"], extension=digest(file.read_bytes()),
                            protocol=digest(file.with_name("Plan.md").read_bytes()))
    print(json.dumps(report, indent=2, allow_nan=False))
