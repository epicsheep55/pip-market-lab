"""Offline supporting-clock challenge for the predeclared collection teams."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
NEWS = HERE.parents[1]
TEAMS = ("dataset", "robustness", "opportunity", "execution", "costs")
DAY = date(2026, 12, 30)


def data(path):
    return json.loads(path.read_bytes())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def utc(text):
    require(type(text) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", text),
            "missing or ambiguous UTC stamp")
    return datetime.fromisoformat(text)


def day(text):
    parsed = date.fromisoformat(text)
    require(parsed.isoformat() == text, "noncanonical date")
    return parsed


def time_check(row, results):
    key = row["id"]
    publication = day(row["published_date"])
    first = utc(row["seen_utc"])
    require(first.date() == DAY and publication <= (first + timedelta(hours=14)).date(), key + " chronology")
    if row["published_utc"] is not None:
        explicit = utc(row["published_utc"])
        require(explicit <= first and (explicit - timedelta(hours=12)).date() <= publication
                <= (explicit + timedelta(hours=14)).date(), key + " UTC ordering")
        results["explicit_clock"].append(key)
    age = (DAY - publication).days
    if age > 90:
        results["historic"].append(key)
    if age == 90:
        results["boundary"].append(key)
    if row["related_date"] is not None and day(row["related_date"]) > DAY:
        results["future_related"].append(key)
    if row["supersedes"] is not None:
        results["correction_review"].append(key)
    if len(row["listings"]) > 1:
        results["multiple_listings"].append(key)


def historic(rows):
    docs = {item["event_id"]: item for item in data(NEWS / "robustness/Evidence.json")}
    sector = NEWS.parent / "world33/sector"
    filings = {r["adsh"]: r for r in map(json.loads, (sector / "sales.jsonl").read_bytes().splitlines())}
    fetched = utc(data(sector / "source.json")["retrieved_utc"])
    accession = set()
    for event in rows:
        doc = docs[event["id"]]
        filed = filings[doc["adsh"]]
        require(doc["adsh"] in event["fact"] and doc["adsh"] not in accession, "shared archive miscount")
        accession.add(doc["adsh"])
        require(doc["url"] == event["url"] and doc["issuer_id"] == filed["issuer_id"]
                and doc["filed"] == event["published_date"] == filed["filed"]
                and doc["period"] == event["related_date"] == filed["period"]
                and doc["seen_utc"] == event["seen_utc"] and fetched <= utc(event["seen_utc"])
                and day(doc["period"]) < day(doc["filed"])
                and event["published_utc"] is None and doc["historic"] is True
                and "historical" in event["fact"].lower(), "backdated filing")
    return {"distinct_accessions": len(accession), "archive_urls": len({e["url"] for e in rows})}


def halts(rows):
    source = data(NEWS / "execution/Receipt.json")
    require(utc(source["requested_utc"]) <= utc(source["seen_utc"]), "halt capture order")
    dates = {datetime.strptime(d, "%m/%d/%Y").date(): n for d, n in source["dates_in_halt_field"].items()}
    fields = source["fields_populated"]
    witness = data(NEWS / "execution/Associations.json")
    notes = data(NEWS / "execution/Coverage.json")["publication_basis"]
    require("pubDate" in notes and "29 Dec 2026" in notes and "placeholder" in notes, "publication day witness")
    require(witness["source_sha256"] == source["sha256"], "halt capture mismatch")
    facts = {r["id"]: r for r in witness["facts"]}
    for event in rows:
        record = facts[event["id"]]
        require(event["url"] == source["url"] == witness["source_url"]
                and source["seen_utc"] == witness["seen_utc"] == event["seen_utc"]
                and record["publication_day"] == event["published_date"] == "2026-12-29"
                and event["published_utc"] is None and record["resumption_confirmed"] is None,
                "halt clock promoted")
        require(len(event["listings"]) == 1 and event["category"] == "halt" and
                all(event["listings"][0][k] == record[k] for k in ("venue", "country", "symbol", "instrument_id")),
                "halt venue transfer")
        require(record["quote_schedule"].split()[0] == record["trading_schedule"].split()[0]
                == event["related_date"] and day(record["halt_day"]) <= day(event["related_date"])
                and "do not confirm actual resumption" in event["fact"]
                and "unverified" in event["watch"], "schedule promoted to resumption")
    return {"oldest_halt_date": min(dates).isoformat(), "halt_dates_over_90_days":
            sum(n for d, n in dates.items() if (DAY-d).days > 90),
            "quote_schedule_fields": fields["ResumptionQuoteTime"],
            "trade_schedule_fields": fields["ResumptionTradeTime"], "actual_reopening_proof": False,
            "witness_only": [event["id"] for event in rows]}


def israel(rows):
    folder = NEWS / "opportunity"
    text = (folder / "Review.md").read_text(encoding="utf-8")
    excluded = "https://towersemi.com/2026/12/30/12172026/"
    require(excluded in text and all(r["url"] != excluded for r in rows), "repost counted")
    tower = {"2026-11-03": "13:05:15", "2026-11-02": "14:04:28"}
    proofs = {r["id"]: r for r in data(folder / "Associations.json")}
    leumi = {r["url"]: r for r in data(folder / "months/Events.json")}
    labels = {"XTAE": ("TASE", "Tel Aviv Stock Exchange"), "NYSE": ("NYSE",), "XNAS": ("Nasdaq",)}
    linked, multi = 0, 0
    for event in rows:
        proof = proofs[event["id"]]
        require(proof["issuer_url"] == event["url"], "disclosure association")
        for pos in event["listings"]:
            evidence = [r for r in proof["evidence"] if all(r[k] == pos[k] for k in ("country", "venue", "symbol"))]
            require(len(evidence) == 1 and pos["symbol"] in evidence[0]["basis"]
                    and any(label in evidence[0]["basis"] for label in labels[pos["venue"]]), "venue evidence")
            if evidence[0]["url"] != event["url"]:
                other = leumi[evidence[0]["url"]]
                require(utc(other["seen_utc"]) <= utc(event["seen_utc"]), "later linkage")
            linked += 1
        if len(event["listings"]) > 1:
            require(event["category"] in {"operations", "earnings"}, "instrument claim transferred")
            multi += 1
        if event["listings"][0]["symbol"] == "TSEM":
            local_time = tower[event["published_date"]]
            stated = event["published_date"] + "T" + local_time + "+02:00"
            require(local_time + " at UTC+02:00" in text and datetime.fromisoformat(stated) == utc(event["published_utc"]),
                    "Tower time shift")
        else:
            require(event["published_utc"] is None, "unconfirmed IL zone")
        if event["url"] in leumi:
            original = leumi[event["url"]]
            require(all(event[k] == original[k] for k in ("published_date", "published_utc", "seen_utc", "related_date")),
                    "Leumi discovery shift")
            if event["category"] == "capital":
                require(event["related_date"] == "2026-12-29" and event["published_date"] == "2026-12-30",
                        "repurchase versus filing")
    return {"issuer_links": linked, "multi_venue_documents": multi}


def technology(rows):
    folder = NEWS / "dataset"
    lead = {obs["id"]: obs for obs in data(folder / "lead.json")}
    support = data(folder / "coverage/Proof.json")
    evidence = {e["id"]: e for e in support["evidence"]}
    amazon = {e["id"]: e for e in data(folder / "coverage/Clock.json")["observations"]}
    parent_check = next(e["at_utc"] for e in support["checks"] if "3m-expands" in e["url"])
    for event in rows:
        key = event["id"]
        if key in lead:
            doc = lead[key]
            tag = doc["tag"]
            record = data(folder / "log" / (tag + ".json"))
            observed = data(folder / "log" / (tag + ".seen.json"))
            require(record["url"] == event["url"] and record["sha256"] == observed["sha256"]
                    and utc(record["started_utc"]) <= utc(record["retrieved_utc"]) <= utc(event["seen_utc"])
                    and observed["seen_utc"] == event["seen_utc"] and doc["date"] == event["published_date"]
                    and doc["period"] == event["related_date"],
                    "US publication versus retrieval " + key)
            require(set(doc["symbols"]) == {s["symbol"] for s in event["listings"]}, "US scope " + key)
            if doc["printed"].endswith(" EST"):
                stamp = datetime.strptime(doc["printed"], "%B %d, %Y %I:%M %p EST")
                require(stamp.replace(tzinfo=timezone(timedelta(hours=-5))) == utc(event["published_utc"]),
                        "explicit EST " + key)
            else:
                require(event["published_utc"] is None, "date only " + key)
            if tag == "amd-hpe":
                require("would ship" in event["fact"] and "working" in event["fact"], "shipments claimed")
        else:
            proof = evidence[key]
            require(all(proof[k] == event[k] for k in ("url", "seen_utc", "published_date"))
                    and proof["age_days"] == (DAY-day(event["published_date"])).days, "support date " + key)
            require(event["published_utc"] is None, "unsupported publication clock " + key)
            if key in amazon:
                require(amazon[key]["independently_confirmed_published_utc"] is None
                        and amazon[key]["datePublished"] is None, "new clock evidence")
            if "singapore" in key:
                require(utc(parent_check) <= utc(event["seen_utc"]) and "propos" in event["fact"].lower()
                        and "under discussion" in event["fact"].lower(), "allocation overstated")
    return {"amazon_missing_zone": sorted(amazon), "parent_link_seen_utc": parent_check}


def policy(rows):
    source = NEWS / "costs"
    calendar = {r["issuer"]: r for r in data(source / "Calendar.json")}
    fed = data(source / "FedDecision.json")
    records = {r["receipt"]: r["observations"] for r in data(source / "FederalReserve.json")["source_records"]}
    statement = records["FedDecision.json"]
    require(statement["release_time_as_printed"] == "2:00 p.m. EST", "new publication zone")
    explicit = datetime.combine(day(statement["published_date"]), datetime.min.time(),
                                tzinfo=timezone(timedelta(hours=-5))) + timedelta(hours=14)
    boi_notes = (source / "reversal/Source.md").read_text(encoding="utf-8")
    for row in rows:
        c = calendar[row["issuer"]]
        require(not row["listings"] and row["category"] == "macro" and c["announcement_utc"] is None,
                "policy attribution or schedule clock")
        if row["issuer"] == "Federal Reserve":
            require(explicit == utc(row["published_utc"]) == utc(statement["published_utc"])
                    and row["published_date"] == statement["published_date"] and row["url"] == fed["url"]
                    and utc(fed["started_utc"]) <= utc(fed["seen_utc"]) <= utc(row["seen_utc"])
                    and row["related_date"] is None and c["announcement_date"] is None
                    and c["meeting_end"] == "2027-01-27", "Fed meeting versus release")
        else:
            require(row["issuer"] == "Bank of Israel" and row["url"] in boi_notes
                    and row["seen_utc"][11:19] in boi_notes and row["published_utc"] is None
                    and row["published_date"] == "2026-11-23"
                    and row["related_date"] == c["announcement_date"] == "2027-01-04"
                    and c["future_effective_date"] == "2027-01-07"
                    and utc(c["seen_utc"]) <= utc(row["seen_utc"])
                    and "schedul" in row["fact"].lower(), "BOI revision versus action date")
    return {"next_meeting_end": calendar["Federal Reserve"]["meeting_end"],
            "scheduled_announcement": calendar["Bank of Israel"]["announcement_date"],
            "scheduled_utc": None}


def verify():
    output = {k: [] for k in ("pending", "historic", "explicit_clock", "boundary",
                              "future_related", "multiple_listings", "correction_review")}
    output["synthetic"] = runpy.run_path(str(HERE / "fixtures.py"))["verify"]()
    tracked = {}
    inventory_time = utc(data(NEWS.parent / "world33/operator/Cutoff.json")["asof"])
    times = []
    for team in TEAMS:
        path = NEWS / team / "Events.json"
        if not path.is_file():
            output["pending"].append(team)
            continue
        raw = path.read_bytes()
        rows = json.loads(raw)
        tracked[team] = {"sha256": sha256(raw).hexdigest(), "rows": len(rows)}
        for row in rows:
            time_check(row, output)
            times.append(utc(row["seen_utc"]))
        reviewer = {"robustness": historic, "execution": halts, "costs": policy, "opportunity": israel,
                    "dataset": technology}.get(team)
        if reviewer is not None:
            output[team] = reviewer(rows)
    output["files"] = tracked
    output["observation"] = {"min": min(times).isoformat(), "max": max(times).isoformat(),
                             "seen_by_inventory_assembly": sum(t <= inventory_time for t in times)}
    return output


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
