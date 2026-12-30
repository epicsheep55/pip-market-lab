"""Detect double use of a date and the error from subtracting one marked gain."""
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
PIN = "6fcb70a13adbe8dc15ec5164131f843507ef102e6b01958b292d23f1e8c08d55"


def verify():
    data = (HERE/"Independent.json").read_bytes()
    if sha256(data).hexdigest()!=PIN:
        raise ValueError("receipt changed")
    prior = json.loads(data)
    if runpy.run_path(str(HERE/"verify.py"))["verify"]()!=prior:
        raise ValueError("recalculation changed")
    ledgers, _ = runpy.run_path(str(HERE/"records.py"))["read"]()
    index = {(v["start"],v["cost"],v["policy"]):{d[:7]:c for d,_,c in v["monthly"]} for v in ledgers}
    errors = []
    for r in prior["cases"]:
        if r["cross"]!=r["primary"] or r["cross_month"]!=r["primary_month"]:
            raise ValueError("dates or paired outcomes differ")
        changes = index[r["start"],r["cost"],r["policy"]]
        naive = r["original"]["cash_cents"] - changes[r["primary_month"]]
        errors.append(naive-r["primary"]["cash_cents"])
        if r["max_drop_bp"] is not None and (r["at_limit_cents"],r["next_cents"])!=(800,799):
            raise ValueError("price boundary changed")
    if (len(errors), min(errors), max(errors), errors.count(0))!=(24,-5,9,0):
        raise ValueError("subtraction errors changed")
    return {"naive_subtraction_wrong":len(errors),"minimum_error_cents":min(errors),
            "maximum_error_cents":max(errors),"unique_selected_months":sorted({c["primary_month"] for c in prior["cases"]}),
            "at_least_800_cents":{test:{name:sum(c[test][name]>=800 for c in prior["cases"])
                for name in ("cash_cents","converted_cents")} for test in ("original","primary")},
            "research_only":True, "orders":0}


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
