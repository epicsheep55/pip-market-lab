"""One offline read of pinned, already acquired public disclosure projections."""
import csv
from datetime import datetime, date, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORLD = HERE.parents[1]/"world33"
SECTOR = WORLD/"sector"
LISTINGS = WORLD/"operator/Listings.json"
SEEN = "2026-12-30T16:05:05Z"
Q3 = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/2026q3.zip"
PINS = {
    "sales.jsonl":"ab6b820a12e902bbec872c51afd87f94cbceeb87be7843329083bb7da47195c2",
    "rows.jsonl":"039f683aec9311e03a74515bce549284954f4ae6cc95efe0fed29c55ba4b8ee6",
    "Archive.json":"0a307a9125ae4d02050cf7b57cbe231848510e2a1f02b4c7b9aec82aee434ed0",
    "sub.csv":"fadeff141e635208e13de3357bfb8549b91ebd5df1b7204268f30d7bfac89580",
    "facts.csv":"da35c6fdb2089df981c1aeec78d62426dd1e9b20942d6a3c12a2bbb4c29020c3",
    "lines.csv":"339e915075a58fad9fe317406f3e3d1c3062a3ee445e3a0ca0ffcc8d7f007d94"
}


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read_csv(name):
    with (SECTOR/name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def scope():
    assert digest(HERE/"Scope.md")=="06d336910f4a80f777890e8bfefe261a0a7b4b2e5a90bd6f67244113ec3949ad"
    assert digest(LISTINGS)=="09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
    for fname,pin in PINS.items():
        assert digest(SECTOR/fname)==pin
    arch = json.loads((SECTOR/"Archive.json").read_bytes())
    assert arch["url"]==Q3 and arch["http"]==200 and arch["result"]=="received"
    directory = json.loads(LISTINGS.read_bytes())
    assert arch["retrieved_utc"] < directory["generated_utc"] < SEEN
    cases = [d for d in directory["rows"]
             if (d["country"],d["kind"])==("US","common")
             and d.get("revenue_period")=="2026-06-30" and d.get("revenue_usd")
             and Decimal(0)<Decimal(d["revenue_usd"])<100_000_000]
    sales = {r["issuer_id"]:r for r in map(json.loads,(SECTOR/"sales.jsonl").read_bytes().splitlines())
             if r["below_100m"]}
    assert len(cases) == len(sales) == 23 and {r["issuer_id"] for r in cases}==sales.keys()
    chosen = {}
    for r in sorted(cases,key=lambda x:(x["sector"],x["symbol"])):
        assert r["venue"]=="XNAS" and r["industry_basis"]=="filing" and r["revenue_source"]=="sec_fsds_2026q3"
        s=sales[r["issuer_id"]]
        assert r["revenue_usd"]==s["revenue_usd"] and s["currency"]=="USD"
        chosen.setdefault(r["sector"],r)
    return list(chosen.values()), sales


def artifacts():
    sample,sales = scope()
    assert [d["symbol"] for d in sample]==["TULP","ALMU","ABAT","AMST","QNME","RAVE"]
    submissions, facts, lines = (read_csv(fname) for fname in ("sub.csv","facts.csv","lines.csv"))
    seen = datetime.fromisoformat(SEEN).date()
    output,proof=[],[]
    for row in sample:
        cik=row["issuer_id"]
        sale=sales[cik]
        adsh=sale["adsh"]
        symbol=row["symbol"]
        # Use the filing's primary CIK, not the accession prefix of the submitter.
        relevant=[r for r in submissions if "sec:cik:"+r["cik"].zfill(10)==cik]
        match, = (r for r in relevant if r["adsh"]==adsh)
        assert not any(r["form"]=="10-K/A" and r["period"]==match["period"] for r in relevant)
        assert match["form"]=="10-K" and (match["fp"],match["fy"],match["fye"])==("FY","2026","0630")
        assert match["filed"]==sale["filed"].replace("-","") and sale["period"]=="2026-06-30"
        assert match["period"]==sale["period"].replace("-","") and match["sic"].zfill(4)==row["sic"]
        fact, = (r for r in facts if r["adsh"]==adsh)
        pre, = (r for r in lines if r["adsh"]==adsh and r["stmt"]=="IS" and r["inpth"]=="0")
        assert fact["version"]==pre["version"] and fact["version"].startswith("us-gaap/")
        assert fact["tag"]==pre["tag"]==sale["tag"]
        assert fact["value"]==sale["revenue_usd"] and fact["ddate"]==match["period"]
        assert (fact["uom"],fact["qtrs"],fact["segments"],fact["coreg"])==("USD","4","","")
        assert Decimal(fact["value"])%1==0
        amount=f"{Decimal(fact['value']):,.0f}"
        ident="us-"+symbol.lower()+"-fy26-10k"
        filed=date.fromisoformat(sale["filed"])
        assert date.fromisoformat(sale["period"])<filed<seen-timedelta(days=90)
        issuer=row["name"].removesuffix(" - Common Stock")
        assert issuer!=row["name"] and issuer==issuer.strip()
        message=(f"Historical 10-K {adsh}. The annual income statement for June 30, 2026 "
                 f"reports USD {amount} under {fact['tag']}.")
        output.append(dict(
            id=ident,issuer=issuer,category="filing",headline=f"{symbol} annual revenue filed in September 2026",
            listings=[dict(country="US",venue=row["venue"],symbol=symbol,instrument_id=cik)],
            fact=message, watch="Check for a later quarterly statement or amendment before using this historical amount.",
            url=Q3,source="SEC Financial Statement Data Sets, 2026 Q3",published_date=sale["filed"],
            published_utc=None,seen_utc=SEEN,related_date=sale["period"],supersedes=None))
        proof.append(dict(event_id=ident,url=Q3,symbol=symbol,issuer_id=cik,adsh=adsh,tag=sale["tag"],
                          version=fact["version"],revenue_usd=fact["value"],filed=sale["filed"],
                          period=sale["period"],seen_utc=SEEN,form="10-K",historic=True,
                          checked_after_quarter=False,amendment_in_q3=False))
    assert len({p["adsh"] for p in proof})==len(output)==6
    return {"Events.json":output,"Evidence.json":proof}

