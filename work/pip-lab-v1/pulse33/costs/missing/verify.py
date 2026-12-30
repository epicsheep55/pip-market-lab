"""PIP-601 cutoff audit. Reads the five original records only. Never creates a quote."""
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"attribution"
ARCH=HERE.parents[1]/"operator"/"paper"/"forward"
PINS={
    BASE/"Release.json":"de6998f879b32d2fc09b89de4190e0c4080591c41ae24c717f756c523d23c468",
    ARCH/"c2.json":"2a933ec48358ecd5c7ec0692fdc8b2619df3bab985f7e3bcc8d0f1d8bb0fb34c",
    ARCH/"Gap.md":"86284fe2070ecdbb623e17da026debcfc699bc943b60c72dc5d7d2226ac7e6f4",
    ARCH/"Result.json":"b95430d96015856ea1192f6203e73f4fd5122cb1061218acb447fc25c1dfa509",
    ARCH/"Breakdown.json":"8399d16ca13dffaa10d2634073d3d502ee746c0f316f944fc5df312bc0ec83dc",
}


def read(path):
    return json.loads(path.read_bytes())


def display(v):
    # Fraction supports tie-to-even rounding to integral nanodollars without float conversion.
    n=round(v*1_000_000_000)
    return ("-" if n<0 else "")+f"{abs(n)//1_000_000_000}.{abs(n)%1_000_000_000:09d}"


def verify():
    if (sys.version_info[:2]!=(3,12) or sys.flags.optimize or not sys.dont_write_bytecode
            or not sys.flags.no_site or not sys.flags.isolated):
        raise ValueError("Use Python 3.12 -B -I -S")
    for path,digest in PINS.items():
        assert sha256(path.read_bytes()).hexdigest()==digest,path.name
    for name,digest in read(BASE/"Release.json").items():
        assert sha256((BASE/name).read_bytes()).hexdigest()==digest
    assert not (ARCH/"c1.json").exists() and not (ARCH/"c1.started").exists()
    model=run_path(str(BASE/"attribution.py"))
    first=read(BASE/"FirstFour.json")
    assert model["run"](True)==first
    result=model["run"](False)
    docs,pins=model["load"](False)
    assert list(docs)==["a1","a2","b1","b2","c2"]
    assert pins==dict(first["file_sha256"],c2=PINS[ARCH/"c2.json"])
    assert model["screen"]("c2",docs["c2"])[1] is None
    # Remove just the later receipt in memory. Do not create an opening.
    no_c2=model["evaluate"]({k:v for k,v in docs.items() if k!="c2"})
    assert result["fixed"]==no_c2["fixed"] and result["intervals"]==no_c2["intervals"]
    for letter in ("a","b"):
        assert first["intervals"][letter]==result["intervals"][letter]
    subset=result["fixed"]["priced_subset_usd"]
    assert subset==first["fixed"]["priced_subset_usd"]
    assert first["fixed"]["pending"]==4 and result["fixed"]["pending"]==0
    assert result["fixed"]["missing_entry"]==4 and result["fixed"]["unpriced_exit"]==1
    assert result["fixed"]["priced"]==7 and result["fixed"]["all_required_usd"] is None
    assert result["intervals"]["c"]["priced_subset_usd"] is None
    assert result["fixed"]["failures"]=={"condition_unverified":1,"missing":4}
    op=read(ARCH/"Result.json")
    detail=read(ARCH/"Breakdown.json")
    assert op["sources"]==detail["sources"]==result["file_sha256"]==pins
    assert op["orders"]==op["eligible_orders"]==op["matched_news_pairs"]==0
    assert op["cash_baseline_usd"]=="8.00" and op["realized_proceeds"] is None
    assert result["capped_purchases"]==result["orders"]==result["actual_fills"]==0
    assert result["capped_cash_usd"]=="8.000000000"
    final_pair,=[x for x in op["pairs"] if x["period"]=="c"]
    assert final_pair["seen_open"] is None and final_pair["seen_close"]==docs["c2"]["seen"]
    assert final_pair["interval_valid"] is False and final_pair["interval_ns"] is None
    fixed=op["groups"]["fixed"]
    assert fixed["total"]==12 and fixed["counts"]=={"priced":7,"unpriced exit":1,"no observation":4}
    assert all(c["net_of_all"] is None for group in op["groups"].values() for c in group["costs"])
    fixed_rows=[r for r in op["rows"] if r["group"]=="fixed"]
    assert len(fixed_rows)==12
    missing=[r for r in fixed_rows if r["period"]=="c"]
    assert len(missing)==4 and {r["symbol"] for r in missing}==set(model["SYMBOLS"])
    for row in missing:
        assert row["status"]=="no observation" and row["ask"] is None and row["bid"] is None
        assert len(row["model"])==3 and all(m["net"] is None and m["gross_sale"] is None and
            m["entry_charge"]=="0.000000000" and m["ending"]=="8.000000000" for m in row["model"])
    unpriced,=[r for r in fixed_rows if r["status"]=="unpriced exit"]
    assert (unpriced["period"],unpriced["symbol"],unpriced["bid"])==("b","AMZN",None)
    assert docs["b2"]["quote_page"]["quotes"]["AMZN"]["c"] is None
    assert len(unpriced["model"])==3 and all(m["ending"] is None and m["gross_sale"] is None
        and m["net"] is None and m["exit_charge"] is None and
        m["entry_charge"]==result["fixed"]["open_entry_charges_usd"][str(m["per_side_bps"])]
        for m in unpriced["model"])
    gross=[]
    for letter in ("a","b"):
        for ticker in ("AAPL","AMZN","GOOGL","NVDA"):
            if letter=="b" and ticker=="AMZN":
                continue
            enter,exit=(docs[letter+n]["quote_page"]["quotes"][ticker] for n in ("1","2"))
            assert enter["c"]==exit["c"]==["R"]
            gross.append(F(exit["bp"])/F(enter["ap"]))
    assert len(gross)==detail["n"]==7
    assert detail["gap_cost_usd"]==subset["spread"] and detail["midpoint_usd"]==subset["midpoint"]
    gains={}
    for row in fixed["costs"]:
        key=str(row["per_side_bps"])
        f=F(int(key),10_000)
        net=[x*(1-f)-(1+f) for x in gross]
        gains[key]=display(sum(net))
        check=subset["per_side_bps"][key]
        assert gains[key]==row["net_of_priced"]==check["net"]==detail["assumptions"][key]["net_usd"]
        assert row["positive"]==sum(x>0 for x in net)==check["positives"]
        assert display((7+sum(gross))*f)==check["charges"]==detail["assumptions"][key]["extra_cost_usd"]
    assert set(gains)=={"0","5","20"}
    return dict(verified=True,receipts=list(docs),opening_c_missing=True,
                later_receipt_utc=docs["c2"]["seen"],unchanged_without_c2=True,
                fixed_required=12,priced=7,missing_entries=4,unpriced_exits=1,
                fixed_total=None,priced_only_net_usd_by_bps=gains,orders=0,
                capped_cash_usd=op["cash_baseline_usd"],qualifying_sales=0,required_sales=100)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
