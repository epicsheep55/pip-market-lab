"""Build an issuer-file view from a narrow, already sanitized Form C projection."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
WARN=("C/A","C-W","C/A-W")
INFO="https://www.sec.gov/data-research/sec-markets-data/crowdfunding-offerings-data-sets"
DICTIONARY="https://www.sec.gov/dera/data/crowdfund.pdf"
GUIDE="https://www.sec.gov/files/sec-stats-guide-regulation-cf-offerings.pdf"
SOURCE="sec_reg_cf_2026q3"
KEYS={"accession","form","filed","cik","group","issuer","security_type","description"}
BOOL=("royalty","revenue_share","payment_cap","valuation_cap")


def need(value):
    if not value:
        raise ValueError("cf_invalid")


def unique(pairs):
    obj=dict(pairs)
    need(len(obj)==len(pairs))
    return obj


def digest(data):
    return sha256(data).hexdigest()


def validate(rows,policy):
    seen=set()
    for record in rows:
        need(type(record) is dict and record.keys()==KEYS)
        accession=record["accession"]
        need(type(accession) is str and re.fullmatch(policy["ACC"],accession) and accession not in seen)
        seen.add(accession)
        need(type(record["cik"]) is str and re.fullmatch("[0-9]{10}",record["cik"]) and int(record["cik"])>0)
        need(record["form"] in policy["EVENTS"])
        need(record["group"] is None or type(record["group"]) is int and 0<record["group"]<=9999999)
        dt=record["filed"]
        if dt is not None:
            need(type(dt) is str and date.fromisoformat(dt).isoformat()==dt)
        issuer,kind,description=(record[k] for k in ("issuer","security_type","description"))
        if record["form"]!="C":
            need(issuer is kind is description is None)
        if issuer is not None:
            need(type(issuer) is str and policy["entity"](issuer)==issuer)
        need(kind is None or kind in policy["CATEGORIES"].values())
        if description is not None:
            need(type(description) is str and 0<len(description)<=1024)
            for part in description.split(" "):
                need(part in policy["TERMS"] or part=="[redacted]"
                     or re.fullmatch(r"[$%/(),:;.+-]|[0-9]{1,7}(?:\.[0-9]{1,4})?",part))


def instrument(row,labels):
    term=row["description"] or ""
    kind=labels["kind"]
    if kind=="equity_preferred":
        return "preferred_units" if re.search(r"\bunits?\b",term) else "preferred_stock"
    if kind=="equity_common":
        return "common_stock" if row["security_type"]=="Common Stock" or "common stock" in term else "common_equity_other"
    if kind=="mixed" and labels["base_kind"]=="safe" and labels["revenue_share"]:
        return "safe_plus_revenue_share"
    if kind=="other":
        if term=="profit participation agreement":
            return "profit_participation"
        if term.startswith("film financing"):
            return "film_financing"
        if re.search(r"\bunits?\b",term):
            return "unspecified_units"
    return kind


def timing(row,events):
    if not events:
        return "none"
    if any(not x["filed"] for x in events):
        return "date_missing"
    now=row["filed"]
    equal=any(x["filed"]==now for x in events)
    earlier=any(x["filed"]<now for x in events)
    later=any(x["filed"]>now for x in events)
    if equal:
        return "same_day_and_later" if later else "same_day"
    if earlier:
        return "earlier_and_later" if later else "earlier_only"
    return "later_only"


def resolve(records,classify):
    groups=defaultdict(list)
    skips=Counter()
    ties=Counter()
    missing=Counter()
    keep=[]
    for r in records:
        if r["group"] is None:
            missing[r["form"]]+=1
        else:
            groups[(r["cik"],r["group"])].append(r)
    upper="2026-09-30"
    lower="2026-07-01"
    for _,bundle in sorted(groups.items()):
        originals=[r for r in bundle if r["form"]=="C"]
        if not originals:
            skips["warning_without_original"]+=1
            continue
        if any(not r["filed"] for r in originals):
            skips["undated_original"]+=1
            continue
        originals.sort(key=lambda r:(r["filed"],r["accession"]))
        row=originals[0]
        if not lower<=row["filed"]<=upper:
            skips["original_outside_quarter"]+=1
            continue
        tied=[r for r in originals if r["filed"]==row["filed"]]
        if len({(r["issuer"],r["security_type"],r["description"]) for r in tied})!=1:
            skips["same_day_conflict"]+=1
            continue
        ties["matching_same_day_rows"]+=len(tied)-1
        ties["later_originals"]+=len(originals)-len(tied)
        events=[r for r in bundle if r["form"] in WARN]
        counts=Counter(x["form"] for x in events)
        labels=classify(row["security_type"],row["description"])
        need(labels.keys()==set(BOOL)|{"kind","structured_kind","base_kind"}
             and all(type(labels[k]) is bool for k in BOOL))
        url="https://www.sec.gov/Archives/edgar/data/%d/%s/"%(int(row["cik"]),row["accession"].replace("-",""))
        keep.append(dict(row,**labels,instrument=instrument(row,labels),
                         warnings={k:counts[k] for k in WARN},chronology=timing(row,events),accession_url=url))
    keep.sort(key=lambda r:(r["filed"],r["accession"]))
    return keep,dict(held_groups=dict(skips),duplicate_originals=dict(ties),ungrouped_records=dict(missing))


def summarize(rows):
    revenue=[x for x in rows if x["revenue_share"]]
    return dict(rows=len(rows),issuer_count=len({x["cik"] for x in rows}),named=sum(x["issuer"] is not None for x in rows),
        date_first=min((x["filed"] for x in rows),default=None),date_last=max((x["filed"] for x in rows),default=None),
        categories={k:dict(Counter(x[k] or "unspecified" for x in rows)) for k in
                    ("security_type","structured_kind","kind","instrument","chronology")},
        flags={k:sum(x[k] for x in rows) for k in BOOL},
        warning_events={k:sum(x["warnings"][k] for x in rows) for k in WARN},
        groups_with_warnings={k:sum(x["warnings"][k]>0 for x in rows) for k in WARN},
        no_matching_warnings=sum(not any(x["warnings"].values()) for x in rows),
        revenue_issuers=len({x["cik"] for x in revenue}),
        revenue_amended=sum(bool(x["warnings"]["C/A"]) for x in revenue),
        revenue_hybrids=sum(x["kind"]=="mixed" for x in revenue),
        revenue_withdrawal_warnings=sum(bool(x["warnings"]["C-W"]) for x in revenue),
        revenue_capped=sum(x["payment_cap"] for x in revenue))


def rebuild(folder):
    intake=run_path(str(HERE/"observe.py"))
    policy=run_path(str(HERE/"project.py"))
    classify=run_path(str(HERE/"coverage/class.py"))["classify"]
    base={n:(folder/n).read_bytes() for n in ("opening.json","archive.json","projection.json","projected.jsonl")}
    start,archive,observed=[json.loads(base[n],object_pairs_hook=unique) for n in ("opening.json","archive.json","projection.json")]
    need(archive["status"]=="received" and archive["http"]==200 and 0<archive["bytes"]<=intake["MAX"])
    need(archive["url"]==intake["URL"] and archive["plan_sha256"]==intake["PIN"]
         and archive["registered_utc"]<archive["started_utc"]<=archive["retrieved_utc"])
    need(all(start[k]==archive[k] for k in start if k!="status"))
    need(digest(base["projected.jsonl"])==observed["projection_sha256"])
    records=[json.loads(x,object_pairs_hook=unique) for x in base["projected.jsonl"].splitlines()]
    validate(records,policy)
    need(len(records)==observed["projected"] and len(records)==sum(observed["forms"].get(k,0) for k in policy["EVENTS"]))
    need(sum(observed["forms"].values())==observed["submissions"])
    need(all(sum(r["form"]==k for r in records)==observed["forms"].get(k,0) for k in policy["EVENTS"]))
    rows,joins=resolve(records,classify)
    encoded=policy["encode"](rows)
    summary=summarize(rows)
    metadata=dict(source=SOURCE,status="ok" if rows else "unavailable",scope="Historical SEC Regulation CF, 2026 Q3 originals only",
        sources=[archive["url"],INFO,DICTIONARY,GUIDE],retrieved_utc=archive["retrieved_utc"],asof=None,
        forms=observed["forms"],submissions=observed["submissions"],original_accessions=observed["original"],
        intake_issues=observed["issues"],archive_sha256=archive["archive_sha256"],
        hashes={k:digest(v) for k,v in dict(base,**{"rows.jsonl":encoded}).items()},
        terms="Private SEC data analysis. SEC and original registrants are the sources.",
        terms_url="https://www.sec.gov/about/privacy-information",
        units="Counts of original primary issuer and filing-number groups. No monetary estimate.",
        limitations=[
            "Original structured fields only. No attachments, contract review or outside-quarter status.",
            "Issuer and SEC file group define an offer here. The anonymous file ordinal is local to this posting.",
            "Only original Form C terms are labeled. A separate warning count cannot establish final legal status.",
            "Redaction or an omitted field can conceal a term. A false flag means no explicit evidence in the projection.",
            "No estimates of minimum investment, entitlement amounts, timing, realized payment, suitability or availability.",
            "No investor jurisdiction, residency or eligibility claim.",
        ],**joins,**summary)
    return {"rows.jsonl":encoded,"source.json":intake["doc"](metadata)}


def finish(folder):
    blobs=rebuild(folder)
    save=run_path(str(HERE/"observe.py"))["save"]
    for name,raw in blobs.items():
        save(folder/name,raw)
    return json.loads(blobs["source.json"])
