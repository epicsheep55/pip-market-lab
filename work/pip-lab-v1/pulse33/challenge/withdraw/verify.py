"""Match original cents, isolated rational replay, ECB valuations and conversion limits."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction as F
import json,runpy

P=Path(__file__).resolve().parent
PINS={"simulate.py":"d2b65a518d8e53ea6acee510702b8eeb6860393db8b643ddabec0c12e5b056b5",
      "Result.json":"0535673c1ddd9d8130119c3b650672905886bdcabb5eb8c5e6fdcb02da029df8",
      "critic/Independent.json":"6fcb70a13adbe8dc15ec5164131f843507ef102e6b01958b292d23f1e8c08d55"}


def need(b,msg):
    if not b:
        raise AssertionError(msg)


def matched(a,b,fields):
    for f in fields.split():
        need(a[f]==b[f],f)


def verify():
    for name,pin in PINS.items():
        need(sha256((P/name).read_bytes()).hexdigest()==pin,name)
    owners=json.loads((P/"Owners.json").read_bytes())
    need({a["id"] for a in owners}=={"challenge","critic","reference"} and
         len(owners)==len({a["file"] for a in owners})==3 and all((P/a["file"]).is_file() for a in owners),"owners")
    result=runpy.run_path(str(P/"simulate.py"))["build"]()
    need(result==json.loads((P/"Result.json").read_bytes()),"main")
    facts=runpy.run_path(str(P/"reference/verify.py"))["verify"]()
    replay=runpy.run_path(str(P/"critic/verify.py"))["verify"]()
    need(replay==json.loads((P/"critic/Independent.json").read_bytes()),"independent")
    def identity(r):
        return tuple(r[k] for k in ("start","months","cost","policy"))
    rates={k:F(v) for k,v in facts["exact_ils_per_usd"].items()}
    paths={(x["start"],x["months"]):x for x in result["exchange_comparisons"]}
    compared=0
    def currency(row,schedule):
        nonlocal compared
        left=rates[schedule["prior_december"]]*800
        right=rates[schedule["endpoint"]]*row["converted_cents"]
        amounts=[round(left),round(right),round(right-left)]
        v=row["valuation"]
        need([F(v[f])*100 for f in ("opening_ils","ending_reference_ils","net_reference_ils")]==amounts,"agorot")
        need(v["nominal_loss"]==(left>right),"sign")
        compared+=1
        return amounts
    for (start,months),schedule in paths.items():
        fields=start[:4]+("_year1" if months==12 else "_full")
        need(currency(schedule["cash_only"],schedule)==facts["control_open_end_change_agorot"][fields],"idle")
    ref={identity(r):r for r in replay["cases"]}
    need(len(ref)==len(result["cases"])==24,"size")
    for x in result["cases"]:
        y=ref.pop(identity(x))
        matched(x,y,"primary_month cross_month losing_months minimum_cents worst_month worst_change_cents below_start max_drop_bp next_cents")
        need(x["best_base_change_cents"]==y["primary_base_gain_cents"],"primary month")
        need(x["at_bound_cents"]==y["at_limit_cents"] and x["first_failed_drop_bp"]==(0 if y["max_drop_bp"] is None else y["max_drop_bp"]+1),"adjacent price")
        need(x["original"]["wire_principal_shortfall_cents"]==y["wire_shortfall_cents"],"wire")
        need(x["net_sale_cents"]+x["residual_cash_cents"]==y["original"]["cash_cents"],"sales")
        for label in ("original","primary","cross"):
            a,b=x[label],y[label]
            matched(a,b,"cash_cents cushion_cents converted_cents converted_net_cents")
            need(a["outgoing_conversion_cents"]==b["conversion_out_cents"] and b["conversion_in_cents"]==12,"fee")
            need(round(F(b["required_ratio"]),10)==F(a["required_ratio"]),"rate threshold")
            if label!="original":
                if b["erased_fraction"] is None:
                    need(a["erased_gain_pct"] is None,"loss concentration")
                else:
                    need(F(a["erased_gain_pct"])==round(F(b["erased_fraction"])*100,6),"erased")
            currency(a,paths[x["start"],x["months"]])
    need(not ref and compared==76,"membership")
    return dict(research_only=True,orders=0,withdrawn_usd="0.00",verified_ils_payout=None,
        cases=len(result["cases"]),monthly_changes=replay["original_changes_checked"],
        exit_price_cases=replay["declines_checked"],currency_comparisons=compared,
        masked_rate_refusals=facts["masked_refusals"],discrepancies=0,
        independent_sha256=PINS["critic/Independent.json"],result_sha256=PINS["Result.json"])


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
