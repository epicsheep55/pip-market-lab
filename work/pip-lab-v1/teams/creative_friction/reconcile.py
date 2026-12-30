"""Verify the three saved analyses, without running signal selection or changing a rule."""
import csv
import datetime as dt
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
OTHER=HERE/"crosscheck"
AUDIT=HERE/"challenge"


def doc(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def demand(ok,label):
    if not ok:
        raise ValueError(label)


def put(path,obj):
    raw=(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
    if not path.exists():
        with path.open("xb") as f:
            f.write(raw)
    demand(path.read_bytes()==raw,path)


def seal(create):
    names=["reconcile.py","Receipt.json","crosscheck/Receipt.json","challenge/Seal.json",
           "challenge/Ledger.json","challenge/Calendar.json"]
    hashes={n:sha(HERE/n) for n in names}
    path=HERE/"ReviewSeal.json"
    if create and not path.exists():
        put(path,dict(UTC=dt.datetime.now(dt.UTC).isoformat(),sha256=hashes,
                      purpose="Reconcile prior scored files. Additional arithmetic holds sales fixed and measures the maximum viable fixed fee at 20 basis points each way."))
    demand(doc(path)["sha256"]==hashes,"review code or inputs")


def validate():
    for folder in (HERE,OTHER):
        for item in ("Receipt.json","Code.json"):
            for name,h in doc(folder/item)["sha256"].items():
                demand(sha(folder/name)==h,name)
    for name,h in doc(HERE/"Freeze.json")["sha256"].items():
        demand(sha(HERE/name)==h,name)
    for name,h in doc(AUDIT/"Seal.json")["hashes"].items():
        demand(sha(AUDIT/name)==h,name)
    demand((HERE/"Sales.csv").read_bytes()==(OTHER/"Sales.csv").read_bytes(),"sale ledger")
    with (HERE/"Sales.csv").open(newline="") as handle:
        rows=list(csv.DictReader(handle))
    lead=doc(HERE/"Results.json")
    second=doc(OTHER/"Results.json")
    critic=doc(AUDIT/"Ledger.json")
    demand(sha(HERE/"Sales.csv")==critic["sales_sha256"],"critic ledger")
    demand(len(rows)==critic["rows"]==lead["repeated_sale_rows"],"row count")
    def bypath(items):
        idx={(r["rule"],r["window"],r["case"]):r for r in items}
        demand(len(idx)==len(items),"unique path ids")
        return idx
    left,right=bypath(lead["paths"]),bypath(second["paths"])
    demand(left.keys()==right.keys() and len(left)==32,"scenario set")
    diffs=bypath(doc(HERE/"Comparisons.json"))
    comparisons=fields=references=0
    limits={}
    for k,a in left.items():
        b=right[k].copy()
        ref=b.pop("thinned_baseline_fraction")
        if k[0]!="original":
            expected=float(Fraction(*ref)) if ref else None
            demand(expected==diffs[k]["thinned_original"],"thinned comparison")
            references+=1
        b["audit"]["wait_entry"]=b["audit"].pop("waiting")
        for name in ("wait_exit","recovered_exit"):
            a["audit"].pop(name)
        demand(a==b,f"replay summary {k}")
        fields+=len(b)
        c=critic["paths"]["/".join(k)]
        checks={"n":a["sales"],"wins":a["wins"],"cost":a["fixed"]+a["other_cost"],
                "gross":a["gross"],"cash":a["cash"],"net":a["net"],"without_best":a["without_best"],
                "ordinary_or_stopped":a["ordinary_or_stop"]}
        for name,val in checks.items():
            demand(val==c[name],f"critic summary {k} {name}")
            comparisons+=1
        if k[0]=="both":
            d=diffs[k]
            attr=critic["attribution"]["/".join(k[1:])]
            for field_key,ck in (("delta_net","delta"),("delta_gross","gross_change"),("saved_cost","charges_saved")):
                demand(d[field_key]==attr[ck],"attribution")
                comparisons+=1
            if k[2]=="standard":
                # Post-score arithmetic only. The underlying net already includes both fixed fees.
                pool=a["net"]+a["fixed"]
                per_leg=(pool-1)//(2*a["sales"]) if pool>0 and a["sales"] else None
                if per_leg is not None:
                    demand(pool-2*a["sales"]*per_leg>0>=pool-2*a["sales"]*(per_leg+1),"threshold")
                limits[k[1]]=dict(before_fixed=pool,largest_profitable_fixed_microdollars_per_leg=per_leg,
                                  net_at_zero_fixed_less_best_win=pool-max(0,a["best"]+2*a["fee"]))
    names={("original",True):"both_original",("original",False):"only_original",
           ("both",True):"both_changed",("both",False):"only_changed"}
    for r in second["partitions"]:
        group=diffs["both",r["window"],r["case"]]["paired_entries"][names[r["rule"],r["matched"]]]
        demand(group=={k:r[k] for k in ("gross","net","sales")},"matched partitions")
    mapping=dict(beat_cash="beats_cash",beat_holds="beats_holds",complete="complete",enough_sales="enough_sales",
                 fewer_sales="less_churn",improved="beats_original",no_best="positive_less_best",stress="stress_positive")
    for test in lead["checks"]:
        independent=second["controls"][test["window"]]
        demand(test["checks"]=={mapping[k]:v for k,v in independent.items()},"decision")
        demand(test["passed"]==all(independent.values()),"decision summary")
    demand(lead["passed"]==all(c["passed"] for c in lead["checks"]),"final outcome")
    receipt=dict(seal=sha(HERE/"ReviewSeal.json"),ledger_sha256=sha(HERE/"Sales.csv"),
                 sale_rows=len(rows),sale_fields=len(rows)*len(rows[0]),paths=len(left),matched_summary_keys=fields,
                 reviewer_exclusions=["wait_exit","recovered_exit"],matched_references=references,
                 matched_purchase_partitions=len(second["partitions"]),matched_decision_tests=2*len(mapping),
                 critic_checks=comparisons,critic_rejected_mutations=len(critic["rejected_mutations"]),
                 candidate_passed=lead["passed"],postscore_fixed_fee_arithmetic_microdollars=limits)
    put(HERE/"Verified.json",receipt)
    print(json.dumps(receipt,indent=2))


if __name__=="__main__":
    demand(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"Python 3.12 -B")
    demand(sys.argv[1:] in (["seal"],["run"]),"seal or run")
    seal(sys.argv[1]=="seal")
    if sys.argv[1]=="run":
        validate()
