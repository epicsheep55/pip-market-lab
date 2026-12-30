"""Compare two completed reconstructions and independent exact-rate boundaries."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from freeze import HERE, LAB, record, sha, load, require

PINS = {
    "Receipt.json":"9dfa00c24c858b604203a6e562cfd68662f482b3bf037e4c22f1ae044d3f02f6",
    "crosscheck/Receipt.json":"e445ca2f18c86747109ede84fc831f6b8ec7a76522bc9a4485174bc8b2d93566",
    "challenge/Receipt.json":"548d37217d32afe949929ba5b9f9e4aa2273567e59ba01760f12bf6ff135c99d"
}


def verify(create=False):
    for file,expected in PINS.items():
        path = HERE/file
        require(sha(path)==expected, file)
        receipt = load(path)
        for item, pin in receipt.get("sha256",receipt).items():
            require(sha(path.parent / item)==pin, item)
    count = Counter()
    max_error = Decimal(0)
    def same(x,y,category):
        require(type(x)==type(y) and x==y, (category, x, y))
        count[category]+=1
    def close(x,y):
        nonlocal max_error
        if x is None or y is None:
            same(x,y,"empty percentages")
            return
        delta = abs(Decimal(str(x))-Decimal(str(y)))
        require(delta<=Decimal("0.000000000051"), (x,y))
        max_error = max(max_error,delta)
        count["derived percentages"]+=1
    results, details, duplicate, extra, sales, decisions = (
        load(HERE/n) for n in ("Results.json","Detailed.json","crosscheck/Results.json",
                              "crosscheck/Details.json","crosscheck/Sales.json","crosscheck/Choices.json"))
    result_sha = sha(HERE/"Results.json")
    require(result_sha==sha(HERE/"crosscheck/Results.json"),"results byte identity")
    prior = load(LAB/"teams/growing_book/Choices.json")
    require(results.keys()==duplicate.keys()==details.keys()==extra.keys()==sales.keys() and len(results)==52, "membership")
    for key,r in results.items():
        a,b = details[key],extra[key]
        require(len(r)==17, "schema")
        for field,x in r.items():
            same(x,duplicate[key][field],"outcomes")
        for x,y in (("start","opening"),("outside_cash","cash_outside"),("peak_remaining","closest_shortfall"),
                    ("first_hit_hours","elapsed_to_double_hours"),("gap","first_missing_hour"),
                    ("open_debit","open_debit"),("reserved_sale_fee","reserve")):
            same(a[x],b[y],"detail")
        same(a["outside_cash"]-a["reserved_sale_fee"],b["spare_after_reserve"],"detail")
        same([t-3600 for t in a["cancellations"]],b["canceled_decisions"],"detail")
        same(a["missing_principal"],b["open_position"]["size"] if b["open_position"] else 0,"detail")
        for x,y in (("n","clean_n"),("peak","clean_peak"),("peak_time","clean_peak_time"),("doubled","clean_hit")):
            same(a["strict"][x],b[y],"pre-gap")
        for x,y in (("settled_draw_pct","draw_pct"),("recover_from_low_pct","gain_to_recover_pct"),
                    ("regain_start_pct","gain_to_start_pct"),("reach_target_pct","gain_to_double_pct")):
            close(a[x],b[y])
        if a["without_top"] is not None:
            for x in ("n","peak","peak_time","doubled","draw","high_time","high_before_draw","low","low_time","recovered","prefix"):
                same(a["without_top"][x],b["without_best"]["end" if x=="prefix" else x],"winner omission")
            same(a["positive_best"],b["without_best"]["removed"],"winner omission")
        else:
            same(None,b["without_best"],"winner omission")
        for row, verify_row in zip(a["observations"],sales[key],strict=True):
            event = dict(zip(("decision","symbol","size","when","kind","net","cash","role"),row,strict=True))
            event.update(entry=row[0]+3600,debit=row[2]+3100,receipt=row[2]+3100+row[5],before=row[6]-row[5])
            require(event.keys()==verify_row.keys(), "sale record")
            for field,x in event.items():
                same(x,verify_row[field],"sales")
        if key in decisions:
            group, _, phase = key.split("|")
            same(a["funding_reviews"],decisions[key]["checked_reviews"],"monthly coverage")
            same(decisions[key]["checked_scores"],72,"monthly coverage")
            for m,role in prior[group+"/"+phase].items():
                same(role,decisions[key]["assignment"][m],"monthly choices")
    proof, rates = load(HERE/"challenge/Proof.json"), load(HERE/"Rates.json")
    for check,raw in zip(proof["wallet_months"],rates["steady"],strict=True):
        same(check["monthly_percent"],raw["net_pct"],"illustration")
        same(check["first_monthly_credit"],raw["credits"],"illustration")
        for a,b,places in (("balance_at_credit","crossing_dollars",9),("balance_before_credit","preceding_dollars",9),
                           ("equivalent_days","days",6),("equivalent_months","months",6),("equivalent_days_at_credit","days_if_monthly",6)):
            same(check[a],f"{Decimal(raw[b]):.{places}f}","illustration")
    for check,raw in zip(proof["target_days"],rates["deadlines"],strict=True):
        same(check["days"],raw["days"],"illustration")
        for a,b in (("daily_percent","daily_pct"),("equivalent_monthly_percent","equivalent_monthly_pct")):
            v = Decimal(raw[b])
            same(check[a]["rounded_nearest"],f"{v:.6f}","illustration")
            same(Decimal(check[a]["lower_fails"])<v<=Decimal(check[a]["upper_suffices"]),True,"adjacent threshold")
    mutations = 0
    for x,y in ((None,0),(1,True),("0",0),(15999999,16000000),(3600,7200)):
        try:
            same(x,y,"mutation")
        except ValueError:
            mutations += 1
    require(mutations==5,"mutation test")
    result = dict(sources=PINS, code=sha(Path(__file__).resolve()), common_result_sha256=result_sha, matched=dict(count),
                  total=sum(count.values()), rejected_mutations=mutations, max_percentage_point_error=str(max_error), discrepancies=0)
    print(record("Agreement.json",result,create))
    return result


if __name__=="__main__":
    require(sys.argv[1:] in (["publish"],["verify"]),"publish or verify")
    print(verify(sys.argv[1]=="publish"))
