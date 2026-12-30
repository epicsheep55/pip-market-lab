"""Offline additive check of the single-page OpenFIGI expansion after the first three markets."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
from collections import Counter, defaultdict
import json

HERE=Path(__file__).resolve().parent
REGION=HERE.parent/"opportunity/regions/first"
PIN={"rows.jsonl":"4a89a8f7d0b6c9a0cbc11793efefc0fd5f2835da6b9ea4b02da99e2cb4f3f027",
     "source.json":"c9e6a221b8eec80f081cec7e671611f8b59c6cd984247635f44b955bba270704"}


def require(value, detail):
    if not value:
        raise ValueError(detail)


def evaluate():
    v=run_path(str(HERE/"verify.py"))
    base=v["verify"]()
    require(base["result_sha256"]=="0e8df54b78ce65871a8bacef632eb779a73518a251cf0ba6c5f0f21837d4214c",
            "primary study changed")
    for filename,digest in PIN.items():
        require(sha256((REGION/filename).read_bytes()).hexdigest()==digest,filename)
    model=run_path(str(HERE/"coverage.py"))
    r,meta,proof=model["read_source"](REGION)
    il=model["read_source"](model["DEFAULT"]["opportunity"])[0]
    archive=run_path(str(HERE/"retained.py"))["describe"](REGION)
    require(not archive["hashes"]["unmapped"],"unmatched regional file")
    venues=meta["venues"]
    per_venue=Counter(row["venue"] for row in r)
    require(set(per_venue)<=set(venues),"unexpected venue")
    queries={}
    for code,fields in venues.items():
        excluded=fields["excluded"].get("wrong_exchange",0)
        require(fields["rows"]==per_venue[code] and fields["observed_records"]==per_venue[code]+excluded,
                "unexplained exclusion")
        queries[code]=dict(country=fields["country"],observed=fields["observed_records"],
                           kept=per_venue[code],excluded_wrong_exchange=excluded)
    require(sum(v["observed"] for v in queries.values())==meta["observed_records"] and
            len(venues)==meta["pages"]==meta["calls"],"page accounting")
    for row in r:
        info=venues[row["venue"]]
        require(row["country"]==info["country"] and row["exch_code"] in info["expected_codes"],
                "wrong market")
        require(row["kind"]=="common" and row["price_kind"]=="none" and
                all(row[f] is None for f in ("price","currency","prior","asof","volume")),
                "unexpected price or unsupported status")
    sets=defaultdict(list)
    ticker=defaultdict(set)
    seen=set()
    for row in r+il:
        f,c=row["figi"],row["shareclass_figi"]
        require(f and c and f not in seen,"missing or repeated FIGI")
        seen.add(f)
        sets[c].append((row["country"],row["venue"],row["symbol"]))
        ticker[row["symbol"]].add(c)
    multi=[v for v in sets.values() if len({i[:2] for i in v})>1]
    facts=dict(venue_identifiers=len(seen),class_identifiers=len(sets),
               regional_classes=len({x["shareclass_figi"] for x in r}),
               shared_with_il=len({x["shareclass_figi"] for x in r}&{x["shareclass_figi"] for x in il}),
               multi_venue_classes=len(multi),
               multi_venue_counts=dict(sorted(Counter(str(len(v)) for v in multi).items())),
               multi_venue_all_distinct_tickers=sum(len({i[2] for i in v})==len(v) for v in multi),
               tickers_for_multiple_class_ids=sum(len(c)>1 for c in ticker.values()),
               unique_tickers=len(ticker),issuer_count=None)
    combined=model["summarize"]({**model["DEFAULT"],"regions":REGION})
    require(combined["overall"]["listings"]==base["inventory"]+len(r) and
            combined["overall"]["dated_market"]==base["dated_market"] and
            combined["credit_added"]==combined["verified_investable"]==0,"coverage discrepancy")
    return dict(primary=base["result_sha256"],extra=archive,queries=queries,
                openfigi_only=facts,combined=combined)


if __name__=="__main__":
    raw=run_path(str(HERE/"verify.py"))["wire"](evaluate())
    require(raw==(HERE/"Regions.json").read_bytes(),"regional checklist or source changed")
    print("Regional appendix matched",sha256(raw).hexdigest())
