"""Prior observed issuer evidence, date and identity checks only. No prices read for scoring."""
from collections import Counter
from datetime import date,datetime
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
TEAMS=("costs","dataset","execution","opportunity","robustness")
SOURCES=[f"news33/{team}/Events.json" for team in TEAMS]
FILES=SOURCES+["pulse33/routing/First.json","world33/operator/Listings.json",
              "multi_asset/Source.json","multi_asset/Adjusted.csv","news33/ideas/Coverage.json",
              "pulse33/ideas/event/Plan.md","pulse33/Contract.md","news33/Contract.md"]


def read(rel):
    return json.loads((LAB/rel).read_bytes())


def key(r):
    return r["country"],r["venue"],r["symbol"],r["instrument_id"]


def coverage():
    pins=json.loads((HERE/"Inputs.json").read_bytes())
    assert set(FILES)==set(pins)
    for path,pin in pins.items():
        assert sha256((LAB/path).read_bytes()).hexdigest()==pin,path
    source=read("multi_asset/Source.json")
    with (LAB/"multi_asset/Adjusted.csv").open(encoding="ascii") as stream:
        symbols=next(stream).strip().split(",")[1:]
        dates=[line.partition(",")[0] for line in stream]
    assert dates==sorted(set(dates)) and len(dates)==source["sessions"]
    assert (dates[0],dates[-1])==(source["begin"],source["end"])
    assert symbols==source["symbols"] and "SPY" in symbols
    start,end=dates[0],dates[-1]
    dirs=read("world33/operator/Listings.json")
    lookup={(r["country"],r["venue"],r["symbol"],r["issuer_id"]):r["kind"]
            for r in dirs["rows"] if r["country"]=="US" and r["issuer_id"]}
    events=[e for p in SOURCES for e in read(p)]
    assert len(events)==len({e["id"] for e in events})
    issuer=[e for e in events if e["category"] not in ("macro","filing","halt")]
    assert len(issuer)==len({e["url"] for e in issuer})
    links=[(e,l) for e in issuer for l in e["listings"] if l["country"]=="US"]
    assert all(key(l) in lookup for _,l in links)
    timed=[(e,l) for e,l in links if e["published_utc"] is not None]
    assert all(datetime.fromisoformat(e["published_utc"])<=datetime.fromisoformat(e["seen_utc"])
               for e,l in timed)
    assert all(e["seen_utc"][:10]>end for e in events)
    assert all(date.fromisoformat(e["published_date"])>date.fromisoformat(end) for e in events)
    feed=read("pulse33/routing/First.json")
    assert feed["research_only"] and feed["orders"]==0
    items=feed["items"]
    assert len(items)==feed["summary"]["published"]
    assert all(item["first_seen_utc"][:10]>end for item in items)
    in_range=[item for item in items if start<=item["published_utc"][:10]<=end]
    def covered(items):
        return [item for item in items if any(l["country"]=="US" and l["symbol"] in symbols
                for l in item["listings"])]
    assert not covered(in_range)
    prior=read("news33/ideas/Coverage.json")
    assert prior["bulk_seen_utc"][:10]>end and prior["measured"]==0
    return dict(research_only=True,orders=0,archive=dict(first=start,last=end,sessions=len(dates),
                columns=len(symbols)),primary=dict(documents=len(events),distinct_urls=len({e["url"] for e in events}),
                announcement_count=len(issuer),
                publication_range=[min(e["published_date"] for e in events),max(e["published_date"] for e in events)],
                earliest_observation=min(e["seen_utc"] for e in events),
                categories=dict(sorted(Counter(e["category"] for e in events).items())),
                with_us_listing=len({e["id"] for e,l in links}),us_listing_references=len(links),
                distinct_us_keys=len({key(l) for _,l in links}),
                currently_common=sum(lookup[key(l)]=="common" for e,l in links),
                explicit_us_timestamps=len(timed),
                currently_common_timed=sum(lookup[key(l)]=="common" for e,l in timed),
                exact_labels_current_only=sorted({l["symbol"] for e,l in links if l["symbol"] in symbols}),
                timed_matching_labels=sum(l["symbol"] in symbols for e,l in timed),
                seen_before_archive_end=0,unmeasured_us_links=len(links),unmeasured_documents=len(issuer)),
                feed_metadata_only=dict(entries=feed["summary"]["entries"],published=len(items),
                    update_only=len(feed["update_only"]),invalid=feed["summary"]["invalid"],
                    timestamp_conflicts=sum(i["date_conflict"] for i in items),
                    earliest_observation=min(i["first_seen_utc"] for i in items),
                    publication_within_archive=len(in_range),inside_matching_label=len(covered(in_range)),
                    inside_sources=dict(Counter(item["source"] for item in in_range)),
                    all_label_matches=len(covered(items)),received_inside_archive=0),
                previously_studied_original_filings=prior["events"],verified_windows=0,
                stock_net=None,benchmark_net=None,excess=None)
