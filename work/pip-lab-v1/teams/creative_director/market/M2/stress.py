"""Independent expression in exact fractional cents for M2 edge conditions."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path
import json, sys
assert sys.version_info[:2] == (3, 12)
base = Path(__file__).resolve().parent
def as_money(cents):
    return format(float(cents/100),".2f")

def gain(n, p=3900, mins=12, pp_extra=0, overhead=16400):
    return n*(p*(1-F(2314+pp_extra,10000))-35-mins*F(4000,60))-overhead

def boundary(fn, target):
    lo,hi=0,1
    while fn(hi) < target:
        hi *= 2
    while hi > lo+1:
        mid = (lo + hi)//2
        if fn(mid)<target:
            lo=mid
        else:
            hi=mid
    assert fn(hi) >= target and fn(hi-1) < target
    return hi

def main():
    ref = json.loads((base.parent/"Results.json").read_text())["M2"]["initial"]
    assert as_money(gain(10)) == ref["net_monthly"]
    assert boundary(gain,400000) == ref["minimum_sales_monthly"]
    assert boundary(lambda n: gain(n,overhead=16400*12+96000),4800000) == ref["minimum_first_year_sales"]
    result = {"monthly_cap":200,"target_pre_tax_month_usd":4000,"free_everything": {
            str(p):{"gross_at_cap":p*200,"units_needed":ceil(F(4000,p))}
            for p in (7,12)},
            "required_price_at_volume_usd":{str(n):as_money(boundary(lambda p:gain(n,p),400000))
                                           for n in [10,50,100,150,200]},
            "one_additional_labor_minute":{"monthly_at_cap":as_money(gain(200,mins=13)),
                "year_at_cap":as_money(12*gain(200,mins=13)-96000)},
            "higher_international_fee":{"monthly_at_cap":as_money(gain(200,pp_extra=118)),
                "year_at_cap":as_money(12*gain(200,pp_extra=118)-96000)},
            "base_at_cap":{"monthly":as_money(gain(200)), "year":as_money(12*gain(200)-96000)},
            "one_zero_month_then_cap":{"year":as_money(gain(0)+11*gain(200)-96000),
                "required_equal_units_in_11":boundary(lambda n: gain(0)+11*gain(n)-96000,4800000)},
            "sha256":{p.name:sha256(p.read_bytes()).hexdigest() for p in 
                      [base/"StressPlan.md",base/"stress.py",base.parent/"Results.json"]}}
    data = json.dumps(result,indent=2)+"\n"
    (base/"Stress.json").write_text(data,encoding="utf-8")
    print(data)
if __name__=="__main__":
    main()
