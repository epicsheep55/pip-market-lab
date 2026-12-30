"""Verified issuer announcements, frozen evidence only. No prices or outcomes."""
from collections import Counter
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
import csv
import json

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
PIN = "c8173dd621e9ab6e163e67d77ffb1bb45a841f94e8cf0f61790a00b1a4725b94"


def read(name):
    return json.loads((LAB/name).read_bytes())


def utc(s):
    t = datetime.fromisoformat(s)
    assert t.strftime("%Y-%m-%dT%H:%M:%SZ") == s and s.endswith("Z")
    return t


def key(row, inventory=False):
    field = "issuer_id" if inventory else "instrument_id"
    if inventory and row["country"] == "IL":
        field = "figi"
    return row["country"],row["venue"],row["symbol"],row[field]


def check():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    blob = (HERE/"Inputs.json").read_bytes()
    assert sha256(blob).hexdigest() == PIN
    pins = json.loads(blob)
    for f,h in pins.items():
        assert sha256((LAB/f).read_bytes()).hexdigest() == h, f
    # Only session labels and symbols are decoded. No price column is parsed.
    with (LAB/"multi_asset/Adjusted.csv").open("rb") as f:
        labels = f.readline().decode("ascii").strip().split(",")[1:]
        days = [line[:10].decode("ascii") for line in f]
    prior = read("news33/ideas/Coverage.json")
    assert prior["calendar"] == dict(first=days[0],last=days[-1],sessions=len(days))
    assert len(labels)==len(set(labels))==24 and "SPY" in labels
    assert len(days)==2902 and days==sorted(set(days)) and days[-1]=="2026-07-17"
    source = read("news33/routing/Incoming2.json")
    inventory = read("world33/operator/Listings.json")
    listed = [r for r in inventory["rows"] if r["country"] in ("IL","US")]
    counts = Counter(key(r,True) for r in listed)
    kind = {key(r,True):r["kind"] for r in listed}
    events = {}
    for group,receipt in source["source_arrays"].items():
        fn = f"news33/{group}/Events.json"
        evidence = read(fn)
        assert len(evidence)==receipt["objects"] and pins[fn]==receipt["sha256"]
        for e in evidence:
            assert e["id"] not in events and utc(e["seen_utc"]) >= utc(inventory["generated_utc"])
            assert e["published_date"] <= e["seen_utc"][:10]
            assert all(counts[key(a)]==1 and a["instrument_id"] for a in e["listings"])
            events[e["id"]] = e
    assert len(events)==source["objects"]==24
    assert sum(len(e["listings"]) for e in events.values())==source["associations"]==26
    copies = [e for f in pins if f.startswith("news33/") and f.endswith("/Events.json")
              and f.count("/")==3 for e in read(f)]
    assert len(copies)==7 and all(any((a["seen_utc"],a["url"])==(e["seen_utc"],e["url"])
                                      for a in events.values()) for e in copies)
    exclusions = Counter(e["category"] for e in events.values() if e["category"] in ("macro","halt","filing"))
    assert exclusions=={"macro":2,"halt":2,"filing":6}
    announcements = [e for e in events.values() if e["category"] not in exclusions]
    assert len(set(e["url"] for e in announcements))==len(announcements)==14
    us = [(e,a) for e in announcements for a in e["listings"] if a["country"]=="US"]
    ids = {e["id"] for e,a in us}
    assert len(ids)==12 and len(us)==13
    held = {}
    for e,a in us:
        observed = utc(e["seen_utc"])
        stamped = e["published_utc"] is not None
        if stamped:
            published = utc(e["published_utc"])
            assert published <= observed and published.date().isoformat()==e["published_date"]
        assert not e["supersedes"] and observed.date().isoformat() > days[-1]
        label = a["symbol"]
        k = e["id"]+"/"+label
        assert k not in held
        held[k] = {"common":kind[key(a)]=="common","publication_second":stamped,
                   "label_present":label in labels,"after_calendar":True}
    assert sum(r["common"] for r in held.values())==11
    assert sum(r["publication_second"] for r in held.values())==4
    stamped_common = [k for k,v in held.items() if v["publication_second"] and v["common"]]
    assert Counter(k.split("/")[1] for k in stamped_common)=={"AMD":2,"TSEM":2}
    assert {k.split("/")[1] for k,v in held.items() if v["label_present"]}=={"GOOGL","NVDA"}
    assert all(not held[k]["label_present"] for k in stamped_common)
    archive = read("world33/sector/Archive.json")
    assert read("world33/sector/source.json")["archive"]==archive
    assert archive["retrieved_utc"]==prior["bulk_seen_utc"] and archive["retrieved_utc"][:10]>days[-1]
    with (LAB/"world33/sector/sub.csv").open(encoding="ascii") as f:
        sub = {r["adsh"]:r for r in csv.DictReader(f)}
    assert len(sub)==prior["archived_rows"] and sum(r["form"]=="10-Q" for r in sub.values())==4032
    cases = read("news33/robustness/Evidence.json")
    assert len({c["adsh"] for c in cases})==6
    for c in cases:
        r = sub[c["adsh"]]
        assert r["form"]=="10-K" and date.fromisoformat(r["filed"]).isoformat()==c["filed"]
        assert c["issuer_id"]=="sec:cik:"+r["cik"].zfill(10)
        assert events[c["event_id"]]["category"]=="filing"
    notices = read("pulse33/evidence50/Result.json")["feeds"]["halts"]["records"]
    assert len(notices)==2 and {key(a,True) for a in notices}=={
        key(a) for e in events.values() if e["category"]=="halt" for a in e["listings"]}
    first = read("pulse33/routing/First.json")
    items, updates = first["items"], first["update_only"]
    receipts = {r["source"]:r["seen_utc"] for r in read("pulse33/routing/Receipts.json")}
    assert len(items)==57 and len(updates)==20 and first["summary"]["invalid"]==3
    assert all(r["published_utc"] is None for r in updates)
    for r in items+updates:
        assert r["first_seen_utc"]==r["seen_utc"]==receipts[r["source"]]
        assert utc(r["first_seen_utc"]).date().isoformat()>days[-1]
        if r["known_event_id"]:
            assert events[r["known_event_id"]]["url"]==r["url"]
    overlaps = [sum(bool(r["known_event_id"]) for r in z) for z in (items,updates)]
    assert overlaps==[5,2]
    early = [r for r in items if days[0] <= utc(r["published_utc"]).date().isoformat() <= days[-1]]
    assert len(early)==7 and {r["source"] for r in early}=={"microsoft"} and "MSFT" not in labels
    panel = [r for r in items if any(a["country"]=="US" and a["symbol"] in labels for a in r["listings"])]
    assert len(panel)==20 and {r["source"] for r in panel}=={"nvidia"}
    seen = sorted(e["seen_utc"] for e,a in us)
    return dict(events=len(events),excluded=dict(exclusions),copies=len(copies),announcements=len(announcements),
                us_events=len(ids),us_references=len(us),issuers=len({a["instrument_id"] for e,a in us}),
                common=11,known_publication_seconds=4,missing_publication_seconds=9,
                first_seen=seen[0],last_seen=seen[-1],adjusted_end=days[-1],
                missing_event_windows=len(ids),missing_listing_windows=len(us),admissible=0,
                feed_published=len(items),feed_updates=len(updates),feed_invalid=first["summary"]["invalid"],
                feed_overlap=overlaps,feed_in_period=len(early),feed_missing_post_receipt=len(items),
                feed_panel_label_only=len(panel),by_listing=held)


if __name__=="__main__":
    print(json.dumps(check(),indent=2,sort_keys=True))
