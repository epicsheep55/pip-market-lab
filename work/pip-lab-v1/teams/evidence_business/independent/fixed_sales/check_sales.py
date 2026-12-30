"""Post-result sales-effort challenge. Python 3.12, standard library only."""
import csv
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json
from math import ceil, floor
from pathlib import Path
import sys


HOME = Path(__file__).resolve().parent
PARENT = HOME.parents[1]
MODEL = PARENT.parent / "creative_director/recovery/Model.json"
DATA = PARENT / "Scenarios.csv"
FOLLOWUP = PARENT / "SalesEffort.csv"
FOLLOWUP_REPORT = PARENT / "SalesEffort.json"
assumption = json.loads(MODEL.read_text(encoding="utf-8-sig"), parse_float=F)
assert assumption["cac_cash"] == 20 and assumption["cac_hours"] == F("1.5")
assert assumption["variable_cash"] == 20 and assumption["fee_rate"] == F("0.25")
WAGE = 40
FIXED = assumption["fixed_cash"] + WAGE * assumption["fixed_hours"]
SALES = assumption["cac_cash"] + WAGE * assumption["cac_hours"]
NET = F("0.15") * (1-assumption["fee_rate"])
assert FIXED == 215 and SALES == 80 and NET == F("0.1125")


def cap(first, monthly, contacts):
    if first is None or monthly is None or contacts is None or contacts <= 0:
        return None
    if first < 48000 or monthly < 4000:
        return None
    def works(pennies):
        expense = F(pennies,100) * contacts
        return first - 12*expense >= 48000 and monthly - expense >= 4000
    lo = 0
    hi = floor((monthly - 4000)*100 / contacts) + 1
    while lo + 1 < hi:
        mid = (lo + hi)//2
        if works(mid):
            lo = mid
        else:
            hi = mid
    assert works(lo) and not works(lo+1)
    return F(lo,100)


def trial(n, h, lag, refund, q):
    delivery = assumption["variable_cash"] + WAGE * (h-assumption["cac_hours"])
    intros = n / q
    initial = (12-lag)*n*refund*NET - 12*(FIXED+n*(delivery+SALES)) - assumption["setup_hours"]*WAGE
    stress_gross = (n//2) * (refund/2) * NET
    available_delivery = stress_gross - FIXED - (n//2) * delivery
    flexible = available_delivery - (n//2)*SALES
    fixed = available_delivery - n*SALES
    assert flexible - fixed == n//2*SALES
    full_price = cap(initial, flexible, intros)
    strict_price = cap(initial, fixed, intros)
    answer = dict(
        n=n, h=h, lag=lag, average_client_refund=refund, converted=q, contacts=intros,
        first_year_before_intro_price=initial, variable_cost_stress=flexible,
        fixed_sales_stress=fixed, extra_sales_cost=flexible-fixed,
        full_price=full_price, strict_price=strict_price,
        minimum_original_refund_for_fixed_mature_stress=F(ceil(100*(4000 + FIXED + n*SALES + n//2*delivery)*4 / (NET*n)),100),
    )
    if full_price is not None:
        answer["fixed_sales_at_old_price"] = fixed-full_price*intros
    if strict_price is not None:
        assert 0 <= strict_price <= full_price
        fee = strict_price*intros
        pre = assumption["fixed_cash"] + n*(assumption["variable_cash"] + assumption["cac_cash"]) + fee
        answer.update(
            fixed_sales_at_new_price=fixed-fee,
            fixed_sales_at_next_cent=fixed-fee-intros/100,
            extra_intro_cash_per_month=fee,
            original_annual_after_new_price=initial-12*fee,
            cash_deficit_before_labor_at_last_unpaid_month=lag*pre,
            original_prefund_if_next_outlay_precedes_first_receipt=(lag+1)*pre,
        )
    return answer


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    if sys.version_info[:2] != (3,12) or not __debug__:
        raise SystemExit("Use Python 3.12 with assertions enabled.")
    for invalid in ((None,5000,10), (50000,None,10), (50000,5000,None),
                    (50000,5000,0), (0,0,10), (50000,3999,10)):
        assert cap(*invalid) is None
    assert cap(48000,4000,10) == 0
    with DATA.open("r",encoding="utf-8-sig", newline="") as src:
        observed = list(csv.DictReader(src))
    with FOLLOWUP.open("r",encoding="utf-8-sig",newline="") as src:
        observed_fixed = list(csv.DictReader(src))
    report = json.loads(FOLLOWUP_REPORT.read_text(encoding="utf-8-sig"),parse_float=F)
    assert len(observed_fixed) == report["cases"] == 240
    for source, fingerprint in report["sha256"].items():
        assert digest(PARENT/source) == fingerprint
    comparisons = []
    approved = []
    matched = 0
    keys = product((6,10),(F("4.5"),F("6.5")),(2,4,6),(1,5,10,25),(0,100,250,500,1000))
    for row,fixed,(n,h,lag,exposure,rate) in zip(observed,observed_fixed,keys,strict=True):
        assert [F(row[k]) for k in ("starts_month","hours_batch","lag_months","spend_millions","cash_per_million_usd")] == [n,h,lag,exposure,rate]
        for q, field in ((F(1),"100pct"), (F(1,5),"20pct")):
            a = trial(n,h,lag,F(exposure*rate),q)
            given = row["max_extra_per_introduction_"+field]
            assert a["full_price"] == (F(given) if given else None)
            comparisons.append(a)
            if a["strict_price"] is not None:
                approved.append(a)
            if q == F(1,5):
                expected = dict(starts_month=n,hours_batch=h,lag_months=lag,spend_millions=exposure,
                    cash_per_million_usd=rate,introductions_month=a["contacts"],
                    extra_stress_sales_cost=a["extra_sales_cost"],
                    stressed_month_original=round(a["variable_cost_stress"], 2),
                    stressed_month_fixed_sales=round(a["fixed_sales_stress"], 2),
                    ceiling_original_20pct=a["full_price"],ceiling_fixed_sales_20pct=a["strict_price"])
                assert {k:F(v) if v else None for k,v in fixed.items()} == expected, fixed
                matched += len(expected)
                if (n,h,lag,exposure,rate) == (10, F("6.5"),2,25,1000):
                    assert {k:F(v) for k,v in report["illustration"].items()} == expected
    assert len(comparisons) == 480
    assert report["both_hurdles_with_fixed_sales_effort"] == sum(c["converted"]==F(1,5) for c in approved)
    selected = next(c for c in approved if c["n"] == 10 and c["lag"] == 2
                    and c["h"] == F("6.5") and c["converted"] == F(1,5))
    assert selected["strict_price"] == F("18.32")
    assert selected["fixed_sales_at_new_price"] == F("4000.25")
    assert selected["fixed_sales_at_next_cent"] == F("3999.75")
    assert selected["fixed_sales_at_old_price"] == F("3600.25")
    out = dict(
        design="Post-result sensitivity. Charge full acquisition costs during mature joint stress.",
        count=len(comparisons),
        original_price_exists=sum(t["full_price"] is not None for t in comparisons),
        fixed_price_exists=len(approved),
        previous_ceiling_fails_fixed=sum(t.get("fixed_sales_at_old_price",4000) < 4000 for t in comparisons),
        annual_and_stress_checks="Cents rounded down with the next cent rejected.",
        sales_effort_csv_fields_matched=matched,
        inputs_sha256={p.name:digest(p) for p in (HOME/"Plan.md",Path(__file__),MODEL,DATA,FOLLOWUP,FOLLOWUP_REPORT)},
        selected=selected, passing=approved,
    )
    def encode(v):
        if isinstance(v,F):
            return round(float(v),8)
        raise TypeError(type(v))
    (HOME / "Result.json").write_text(json.dumps(out,default=encode,indent=2)+"\n",encoding="utf-8")
    print("PASS",len(comparisons),"checks and",len(approved),"conditional price limits.",matched,"follow-up fields.")
    print(json.dumps(selected,default=encode,indent=2))


if __name__ == "__main__":
    main()
