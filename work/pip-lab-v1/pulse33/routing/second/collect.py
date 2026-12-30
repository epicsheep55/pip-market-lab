"""Only the two separately declared corporate blog feeds. No I/O on the web at import."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re
import xml.etree.ElementTree as ET


HERE=Path(__file__).resolve().parent
BASE=run_path(str(HERE.parent/"collect.py"))
SITE=run_path(str(HERE/"discovery.py"))
SOURCES={"microsoft":"https://blogs.microsoft.com/feed/","nvidia":"https://blogs.nvidia.com/feed/"}
need=BASE["_need"]
iso=BASE["_iso"]
stamp=BASE["_timestamp"]


def _read(path,pin):
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==pin)
    return json.loads(raw)


EARLIER=_read(HERE.parent/"First.json","b79922b9962690ac91dfb74f2b3ab218482b6f2ba69f2e4a921ecca2dd65e0d0")
PRIOR={x["id"]:x for x in EARLIER["items"]+EARLIER["update_only"]}
DISCOVERY=_read(HERE/"Declarations.json","9d4dd0fd330dd9e5fd860a5475f1ca8dbb5cfca1c8a818e00ce5230e5e27a1d2")
need({x["source"]:x["declared_url"] for x in DISCOVERY if x["declared_url"] and
      x["outcome"]=="received" and x["http_status"]==200}==SOURCES)


def _item(slug,node,seen):
    title=BASE["_text"](node,"title")
    url=BASE["_text"](node,"link")
    need(url.startswith("https://") and SITE["_address"](slug,url)==url)
    pub=BASE["_rss_time"](BASE["_text"](node,"pubDate"))
    need(pub<=seen)
    key=slug+"-"+BASE["_digest"](slug+"\n"+url)[:24]
    prior=PRIOR.get(key)
    need(not prior or prior["url"]==url and stamp(prior["seen_utc"])<=seen)
    same=bool(prior and prior["published_utc"]==iso(pub))
    age=(seen-pub).total_seconds()
    conflict=bool(prior) and not same
    freshness=("date_review" if conflict else "past_day" if age<=86400 else
               "past_week" if age<=604800 else "older")
    return BASE["_identity"](slug) | dict(id=key,url=url,seen_utc=iso(seen),
        first_seen_utc=prior["first_seen_utc"] if prior else iso(seen),
        published_utc=iso(pub),updated_utc=None,age_seconds=int(age),freshness=freshness,
        topic=BASE["_topic"](title),date_conflict=conflict,
        first_overlap=bool(prior),publication_agrees=same if prior else None,
        known_event_id=None,scope="corporate_blog",manual_review_required=True,
        metadata_sha256=BASE["_digest"](json.dumps([title,iso(pub),None])))


def parse(slug,body,seen_utc):
    need(slug in SOURCES and type(body) is bytes and 0<len(body)<=SITE["MAX_FEED"])
    text=body.decode("utf-8-sig")
    need("\0" not in text and not re.search(r"<!\s*(?:DOCTYPE|ENTITY)",text,re.I))
    declaration=re.match(r"^<\?xml\s+[^?]*\?>",text)
    need("<?" not in text[declaration.end() if declaration else 0:])
    tree=ET.fromstring(text)
    need(tree.tag=="rss" and len(tree.findall("channel"))==1)
    rows=tree.findall("channel/item")
    need(len(rows)<=100)
    entries,invalid,duplicates={},0,0
    for row in rows:
        try:
            item=_item(slug,row,stamp(seen_utc))
        except (ValueError,TypeError,IndexError,OverflowError):
            invalid+=1
            continue
        if item["id"] in entries:
            need(entries[item["id"]]==item)
            duplicates+=1
        else:
            entries[item["id"]]=item
    ordered=sorted(entries.values(),key=lambda x:(x["published_utc"],x["id"]),reverse=True)
    return dict(entries=len(rows),items=ordered[:20],invalid=invalid,duplicates=duplicates,
                truncated=max(len(ordered)-20,0))


def build(observations,previous=None):
    """Reduce only returned responses. Suppress duplicate links against the first trial."""
    sources,records,seen=[],[],set()
    old={} if previous is None else {x["id"]:x for x in previous["items"]+previous.get("history",[])}
    held=set(previous.get("held_sources",[])) if previous else set()
    for receipt,body in observations:
        slug=receipt["source"]
        need(slug in SOURCES and slug not in seen and slug not in held and receipt["url"]==SOURCES[slug])
        seen.add(slug)
        origin=next(x for x in DISCOVERY if x["source"]==slug)
        need(stamp(origin["seen_utc"])<=stamp(receipt["started_utc"])<=stamp(receipt["seen_utc"]))
        summary=dict(entries=0,invalid=0,duplicates=0,truncated=0)
        if receipt["outcome"]=="received":
            need(receipt["http_status"]==200 and len(body)==receipt["bytes_read"] and
                 sha256(body).hexdigest()==receipt["body_sha256"])
            try:
                summary=parse(slug,body,receipt["seen_utc"])
                current=summary.pop("items")
                records.extend(current)
                summary["status"]="ok" if current else "empty"
            except (ValueError,ET.ParseError,RecursionError):
                summary["status"]="rejected"
        else:
            need(body==b"")
            held.add(slug)
            summary["status"]="unavailable"
        sources.append(receipt | BASE["_identity"](slug) | summary | dict(feed_url=receipt["url"]))
    for x in records:
        last=old.pop(x["id"],None)
        if last:
            need(last["url"]==x["url"] and stamp(last["seen_utc"])<=stamp(x["seen_utc"]))
            changed=last["metadata_sha256"]!=x["metadata_sha256"]
            need(not changed or stamp(last["seen_utc"])<stamp(x["seen_utc"]))
            if last["date_conflict"] or last["published_utc"]!=x["published_utc"]:
                x.update(date_conflict=True,freshness="date_review")
            x.update(first_seen_utc=last["first_seen_utc"],revision=last["revision"]+int(changed),
                     revision_seen_utc=x["seen_utc"] if changed else last["revision_seen_utc"])
        else:
            x.update(revision=1,revision_seen_utc=x["seen_utc"])
    records.sort(key=lambda x:(x["published_utc"],x["id"]),reverse=True)
    overlap=sum(x["first_overlap"] for x in records)
    incremental=[r["id"] for r in records if not r["first_overlap"]]
    return dict(research_only=True,realtime=False,orders=0,feeds=sources,items=records,
        held_sources=sorted(held),history=list(old.values()),incremental_ids=incremental,
        summary=dict(attempted=len(sources),entries=sum(r["entries"] for r in sources),
                     published=len(records),overlap_first=overlap,additional=len(incremental),
                     by_age=dict(Counter(x["freshness"] for x in records))))


def collect(previous=None):
    """Manual one-pass refresh on the two documented addresses only."""
    if previous is None and (HERE/"Initial.json").is_file():
        previous=json.loads((HERE/"Initial.json").read_bytes())
    held=set(previous.get("held_sources",[])) if previous else set()
    return build([SITE["_get"](slug,url) for slug,url in SOURCES.items() if slug not in held],previous)
