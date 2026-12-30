"""Read-only consistency checks. No parser, fetch, or replay of a public feed."""
from copy import deepcopy
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path


LAB = Path(__file__).resolve().parents[3]
HOME = "pulse33/evidence50/"
PINS = {
    HOME+"first/boi.json": "3d555bc15f616989ee3f9ab8444299c178eb7bd381279c458604b0740428a432",
    HOME+"first/fed.json": "e73fc006343e4bf9d9c05defc8c320dfdad113aa4ea8041d9447990e84d65a35",
    HOME+"first/halts.json": "848874886d14f41e73dc3ab15f640970c4ad303e3fb202c40d6ff293c682a78a",
    HOME+"Result.json": "554667b70e804a529269b7e510d6d18084d0ae3dd0f3047522a183e0bc3ac083",
    HOME+"discovery/home.json": "3edfb7de0ec54a219f8de6167cbbf40ef6f3ffe17c6fa17d2460581e68bae54e",
    HOME+"discovery/index.json": "cbf9314cf8cc32a5cdab15ffaff3cc788942829e97fd5043c2ffdfcbf3b13a00",
    "news33/execution/Events.json": "f8af90f5e1bf1a45706b96b776bf51ddaa38492e5618ea577de5a43911069089",
    "news33/execution/Associations.json": "64f7a61313c061d10c7af5358f10fed5b7e95623622c77cded3ac885a08d8f8f",
    "news33/execution/Receipt.json": "50f328665c78f8e66d700e0d8e799d0ee96b8683cf1bde2997f6e5390c34bd34",
    "news33/costs/FedFeed.json": "617df5f6e64f9ad5fb740a2f4db849110b055c72ca0b774a3a2e4df755d287ec",
    "world33/operator/Listings.json": "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21",
}
CUTOFF = "2026-12-30T16:56:15Z"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(key):
    raw = (LAB/key).read_bytes()
    require(sha256(raw).hexdigest() == PINS[key], "changed receipt")
    return json.loads(raw)


def utc(text):
    dt = datetime.fromisoformat(text)
    require(dt.strftime("%Y-%m-%dT%H:%M:%SZ") == text and dt.utcoffset() == timedelta(0),
            "expected a whole UTC second")
    return dt


def listing(row, field="issuer_id"):
    return row["country"], row["venue"], row["symbol"], row[field]


def review(feeds, evidence):
    old_h, old_f, catalog, events, home, index, old_receipt = evidence
    halts, fed, boi = (feeds[k] for k in ("halts", "fed", "boi"))
    for item in (home, index, fed, halts):
        require(item["http"] == 200 and item["requests"] == 1 and item["raw_retained"] is False,
                "receipt scope")
        require(utc(item["requested_utc"]) <= utc(item["seen_utc"]) <= utc(CUTOFF), "receipt order")
    for feed in (halts, fed):
        require(feed["status"] == "read" and feed["accepted"] == len(feed["records"])
                and all(type(n) is int and n >= 0 for n in feed["counts"].values())
                and feed["items"] == sum(feed["counts"].values()) + feed["accepted"], "feed partition")
    require(fed["items"] == fed["counts"]["older_than_seven_days"] and fed["accepted"] == 0,
            "Fed exclusions")
    require(fed["url"] == old_f["url"] and old_f["http"] == 200 and
            utc(old_f["started_utc"]) <= utc(old_f["seen_utc"]) < utc(fed["requested_utc"]), "Fed order")
    require(fed["sha256"] == old_f["sha256"] and fed["bytes"] == old_f["bytes"], "Fed changed")
    require(halts["within_screen"] == halts["items"]-halts["counts"]["older_than_seven_days"]
            and halts["corporate_actions_screened"] ==
            halts["within_screen"]-halts["counts"]["outside_corporate_action_scope"]
            and halts["accepted"] == halts["corporate_actions_screened"] -
            halts["counts"]["unconfirmed_issuer_or_class"], "M1 exclusion counts")
    require(old_h["source_url"] == halts["url"] and old_h["source_sha256"] != halts["sha256"]
            and utc(halts["requested_utc"])-utc(old_h["seen_utc"]) >= timedelta(minutes=1), "halt comparison")
    require(old_h["receipt_sha256"] == PINS["news33/execution/Receipt.json"]
            and old_receipt["url"] == old_h["source_url"] and old_receipt["sha256"] == old_h["source_sha256"]
            and old_receipt["seen_utc"] == old_h["seen_utc"] and old_receipt["retained_raw"] is False
            and utc(old_receipt["requested_utc"]) <= utc(old_receipt["seen_utc"])
            and old_receipt["observed_items"] == sum(old_receipt["dates_in_halt_field"].values()),
            "earlier halt receipt")
    require(old_h["directory_sha256"] == halts["inventory_sha256"] == PINS["world33/operator/Listings.json"]
            and utc(catalog["generated_utc"]) <= utc(old_h["seen_utc"]), "inventory")
    us = [r for r in catalog["rows"] if r["country"] == "US"]
    require(len(us) == halts["inventory_us"], "US inventory size")
    prior = {}
    for fact in old_h["facts"]:
        event, = [e for e in events if e["id"] == fact["id"]]
        association, = event["listings"]
        key = listing(fact, "instrument_id")
        require(key == listing(association, "instrument_id") and event["issuer"] == fact["issuer"]
                and event["published_date"] == fact["publication_day"] and event["published_utc"] is None
                and event["seen_utc"] == old_h["seen_utc"] and event["url"] == halts["url"]
                and event["category"] == "halt" and fact["reason"] == "M1"
                and fact["resumption_confirmed"] is None, "prior event")
        issue, = [r for r in us if r["symbol"] == fact["symbol"]]
        suffix = {"common": "Common Stock", "adr": "American Depositary Share"}[fact["kind"]]
        require(listing(issue) == key and issue["venue"] == "XNAS" and
                sum(r["issuer_id"] == issue["issuer_id"] for r in us) == 1 and
                issue["name"] == fact["issuer"]+" - "+suffix and issue["kind"] == fact["kind"]
                and issue["line"] == fact["line"], "exact association")
        prior[key] = fact
    require(len(prior) == len(events) == len(old_h["facts"]), "duplicate prior")
    matched = set()
    for r in halts["records"]:
        key = listing(r)
        require(key in prior and key not in matched, "unmatched or duplicate")
        f = prior[key]
        age = (utc(halts["seen_utc"]).date()-date.fromisoformat(r["published_date"])).days
        require(r["category"] == "corporate_action_halt" and r["kind"] == f["kind"] and
                r["published_date"] == f["publication_day"] and r["effective_date"] == f["halt_day"]
                and r["published_utc"] is None and r["available_utc"] == halts["seen_utc"] and
                r["age_calendar_days"] == age and 0 <= age <= 7, "halt timing or type")
        require(r["resumption_confirmed"] is None and r["current_halt_status"] is None
                and all(r[k+"_schedule_listed"] is bool(f[k+"_schedule"]) for k in ("quote", "trading")),
                "resumption evidence")
        matched.add(key)
    require(halts["latest_date"] == max(r["published_date"] for r in halts["records"]),
            "accepted notice date")
    require(boi["status"] == "unverified_feed_address" and boi["requests"] == 0
            and boi["records"] == [] and boi["counts"] == {} and boi["raw_retained"] is False
            and all(boi[k] is None for k in ("items", "accepted", "url", "seen_utc", "latest_date")),
            "unobserved coverage")
    require(boi["directory_receipts"] == {k: PINS[HOME+"discovery/"+k] for k in ("home.json","index.json")}
            and home["official_rss_links"] == index["official_rss_links"] == []
            and boi["directory_url"] == index["url"] and boi["directory_checked_utc"] == index["seen_utc"]
            and utc(home["seen_utc"]) <= utc(index["requested_utc"]), "directory scope")
    return dict(halt_items=halts["items"], within_screen=halts["within_screen"],
                m1_screened=halts["corporate_actions_screened"], exact_prior_matches=len(matched),
                new_linked_identities=0, halt_digest_equal=False, prior_halt_items=old_receipt["observed_items"],
                halt_item_count_delta=halts["items"]-old_receipt["observed_items"], new_notices=None,
                resumption_confirmed=None, fed_digest_equal=True, fed_items=fed["items"],
                fed_in_window=fed["accepted"], boi_items=None, boi_feed_requests=0)


def proof():
    feeds = {k: read(HOME+"first/"+k+".json") for k in ("halts", "fed", "boi")}
    result = read(HOME+"Result.json")
    require(json.dumps(feeds, sort_keys=True) == json.dumps(result["feeds"], sort_keys=True),
            "merged records differ")
    require(result["age_window_calendar_days"] == [0,7] and result["research_only"] is True
            and result["trade_permission"] is False and
            result["orders"] == result["news_sends"] == result["evidence_credit"] == 0, "scope")
    evidence = tuple(read(k) for k in ("news33/execution/Associations.json", "news33/costs/FedFeed.json",
                    "world33/operator/Listings.json", "news33/execution/Events.json",
                    HOME+"discovery/home.json", HOME+"discovery/index.json", "news33/execution/Receipt.json"))
    facts = review(feeds, evidence)
    rejected = []
    for key, field, value in (("fed","seen_utc","2026-12-30T16:56:16Z"),
            ("boi","items",0), ("boi","accepted",0), ("halts","items",0),
            ("row","available_utc","2026-12-30T16:56:16Z"),
            ("row","published_date","2026-12-31"), ("row","resumption_confirmed",True),
            ("row","current_halt_status",False), ("row","kind","other")):
        changed = deepcopy(feeds)
        target = changed["halts"]["records"][0] if key == "row" else changed[key]
        target[field] = value
        try:
            review(changed, evidence)
        except ValueError:
            rejected.append(key+"."+field)
        else:
            raise AssertionError("counterexample accepted")
    return dict(facts, checks=len(rejected), rejected=rejected, merged_matches=3, replayable=False,
                limit="No source body. A change in digest and total count cannot identify additions or removals. The two matches are listing, class and date overlaps. Their exact updates and current status remain unknown. No feed address in two directories does not imply zero notices.")
