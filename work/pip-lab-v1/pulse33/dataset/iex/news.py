"""Synthetic news lineage, revision and page checks. Never invokes a data reader."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import json
from itertools import permutations

HERE=Path(__file__).resolve().parent
ORIGINAL="9ee2545343c9194822de72671352f8f2add4e9484e95761eac14de33737fe702"


def need(x):
    if not x:
        raise AssertionError("synthetic news mismatch")


def load(path,expected):
    need(sha256(path.read_bytes()).hexdigest()==expected)
    return run_path(str(path),run_name="audit_offline")


def inspect(mod):
    parse=mod["parse_news"]
    clock=mod["count_ns"]("2026-12-30T17:00:00Z")
    tick=mod["stamp"]
    day=86400*10**9
    second=10**9
    first=dict(id=41,symbols=["AAPL"],created_at=tick(clock-second),updated_at=tick(clock-second),
               source="benzinga",url="https://example.invalid/story",headline="SYNTHETIC_ONLY_HEADLINE",
               summary="SYNTHETIC_ONLY_SUMMARY")
    compact=lambda item:(item["within_24h"],item["older"],item["mentions"]["AAPL"],item["mentions"]["MSFT"])
    def page(rows,**extra):
        obj=parse(dict(news=list(rows),**extra),clock)
        s=json.dumps(obj,sort_keys=True)
        need("SYNTHETIC_ONLY" not in s and "example.invalid" not in s and obj["orders"]==0 and obj["research_only"] is True)
        return obj

    fixed=dict(first,created_at=tick(clock-day),updated_at=tick(clock))
    stale=dict(first,created_at=tick(clock-day-1),updated_at=tick(clock))
    updated=dict(first,updated_at=tick(clock),symbols=["MSFT"])
    retagged=dict(first,symbols=["MSFT"])
    def outcomes(a,b):
        return sorted({compact(page(items)) for items in permutations([a,b])})

    sources=[{k:v for k,v in first.items() if k!="source"}]+[dict(first,source=v) for v in (
            None,"","  ",True,["benzinga"],"other_unknown","abc\nxyz")]
    result=dict(unattributed_counted=sum(page([r])["within_24h"] for r in sources),
                source_checks=len(sources),
                time_conflict_outcomes=outcomes(stale,first),
                tied_revision_outcomes=outcomes(retagged,first),
                later_revision_outcomes=outcomes(updated,first))
    for key in ("time_conflict_outcomes","tied_revision_outcomes","later_revision_outcomes"):
        result[key]=[list(x) for x in result[key]]
    exact=page([first,dict(first)])
    result.update(exact_duplicates=[exact["duplicated_ids"],exact["within_24h"]],
                  exact_day_count=page([fixed])["within_24h"],
                  older_by_ns_count=page([stale])["older"],
                  duplicate_symbols=page([dict(first,symbols=["AAPL","AAPL","MSFT"])])["mentions"]["AAPL"])
    misses=[dict(first,id=True),dict(first,id=0),dict(first,symbols=["not_tracked"]),
            dict(first,symbols="AAPL"),dict(first,symbols=["AAPL",1]),
            dict(first,created_at=tick(clock+1),updated_at=tick(clock+1)),
            dict(first,updated_at=tick(clock+1)),dict(first,updated_at=tick(clock-2*second)),
            dict(first,updated_at="2026-12-30T16:59:59"),dict(first,updated_at=None),None]
    malformed=page(misses)
    result.update(omitted=malformed["omitted"],omission_partial=malformed["partial"],
                  invalid_pagination_partial=page([first],next_page_token=0)["partial"],
                  page_limit_partial=page([dict(first,id=i) for i in range(1,51)])["partial"],
                  valid_next_page=page([first],next_page_token="synthetic")["partial"])
    # A conflicting article with a new ID is only a mention in this metadata view.
    result["same_link_new_id"]=page([first,dict(first,id=42)])["within_24h"]
    exceptions=0
    for bad in (None,{},dict(news=None),dict(news=[first]*51),dict(news=[first],error=False)):
        try:
            parse(bad,clock)
        except ValueError:
            exceptions+=1
    result["malformed_pages_rejected"]=exceptions
    return result


def check():
    r=inspect(load(HERE/"First.txt",ORIGINAL))
    need(r==dict(
        unattributed_counted=8,source_checks=8,time_conflict_outcomes=[[0,1,0,0],[1,0,1,0]],
        tied_revision_outcomes=[[1,0,0,1],[1,0,1,0]],later_revision_outcomes=[[1,0,0,1],[1,0,1,0]],
        exact_duplicates=[1,1],exact_day_count=1,older_by_ns_count=1,duplicate_symbols=1,
        omitted=11,omission_partial=False,invalid_pagination_partial=False,page_limit_partial=True,
        valid_next_page=True,same_link_new_id=2,malformed_pages_rejected=5))
    return r

if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
