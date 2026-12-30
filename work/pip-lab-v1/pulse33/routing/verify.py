"""Offline only. Inspect retained metadata and local controls, never fetch or write."""
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
PINS = {
    "Receipts.json": "3d1c2f6437a9331009b5e37a19593118f14107bc62a29c896bfc2b5b00052a28",
    "Date.json": "6eab4b925e87180f694a06a16d0836e9008813b85102ce27c4e09b51231ed53b",
    "First.json": "b79922b9962690ac91dfb74f2b3ab218482b6f2ba69f2e4a921ecca2dd65e0d0",
    "second/Declarations.json": "9d4dd0fd330dd9e5fd860a5475f1ca8dbb5cfca1c8a818e00ce5230e5e27a1d2",
    "second/Receipts.json": "9a3cb918930c444135430e4d9bfc7b1e799b2e0a52bc136d5ee5716c6e0972b6",
    "second/Initial.json": "f915189a739c94b34b68dbf8d3371c66542bba61294570bc735305691b0a6a54",
    "wire/PRDirectory.json": "49fd4871373036e33b9765250f6cdb165ce3e6ef1d64626c56fb96217ac56f4b",
    "wire/PRTerms.json": "e5c7915e2e71148fe4bfc2ed2c27dbf9b94c38f5cb2aa7eff9945d8e49a624c1",
    "wire/GlobeDirectory.json": "70087d52a6dd83d876f88063260e28f9d54e28255aa7f7dd588de1208e37a76d",
    "wire/Eligibility.json": "7b37a95b9b2d8b1110b1dd53dc0101afede98ac0cec275c359feade61d0d45ac",
    "Owners.json": "75b89cfde47bdc963881ba0709b189757931ee3ceaa37aff525bceade7862e43",
}


def read(name):
    body = (HERE / name).read_bytes()
    assert sha256(body).hexdigest() == PINS[name], name
    return json.loads(body)


def module(name):
    return run_path(str(HERE / name))


def audit_issuers():
    first, second = read("First.json"), read("second/Initial.json")
    receipts, later = read("Receipts.json"), read("second/Receipts.json")
    declarations = read("second/Declarations.json")
    assert {x["declared_url"] for x in declarations if x["declared_url"]} == {x["url"] for x in later}
    assert len({x["feed_url"] for x in receipts} | {x["url"] for x in later}) == 10
    for report, source in ((first, receipts), (second, later)):
        assert report["research_only"] and not report["realtime"] and report["orders"] == 0
        for summary, original in zip(report["feeds"], source, strict=True):
            assert all(summary[key] == val for key, val in original.items())
    assert Counter(x["http_status"] for x in receipts + later) == {200: 8, 404: 2}
    assert {x["source"] for x in receipts if x["http_status"] != 200} == {"amazon", "alphabet"}
    existing = first["items"] + first["update_only"]
    sources = {r["id"]: r for r in existing}
    assert len(existing) == len(sources) == 77
    assert sorted(existing, key=lambda r:(r["source"],r["id"])) == module("collect.py")["merge"](existing,existing)
    added = []
    for r in second["items"]:
        prior = sources.get(r["id"])
        assert r["first_overlap"] is (prior is not None)
        if prior:
            assert all(prior[k] == r[k] for k in ("url","listings","issuer","source","first_seen_utc","published_utc"))
            assert r["publication_agrees"] and prior["seen_utc"] < r["seen_utc"]
        else:
            added.append(r)
    assert [x["id"] for x in added] == second["incremental_ids"]
    assert Counter(x["source"] for x in added) == {"microsoft":10, "nvidia":1}
    unique = existing + added
    assert len({(r["source"],r["url"]) for r in unique}) == len(unique) == 88
    assert len([x for x in unique if x["known_event_id"]]) == 7
    older, unknown, review, recent = [], [], [], []
    for r in unique:
        if r["published_utc"] is None:
            assert r["age_seconds"] is None and r["freshness"] == "update_only" and r["updated_utc"]
            unknown.append(r)
            continue
        age = datetime.fromisoformat(r["seen_utc"]) - datetime.fromisoformat(r["published_utc"])
        assert age >= timedelta(0) and int(age.total_seconds()) == r["age_seconds"]
        if r["date_conflict"]:
            assert r["freshness"] == "date_review"
            review.append(r)
        elif age > timedelta(days=7):
            assert r["freshness"] == "older"
            older.append(r)
        else:
            recent.append(r)
    assert [x["url"] for x in review] == [read("Date.json")["url"]]
    assert (len(older), len(unknown), len(review), len(recent)) == (67,20,1,0)
    assert (first["summary"]["entries"] + second["summary"]["entries"] ==
            first["summary"]["invalid"] + len(unique) + second["summary"]["overlap_first"] == 108)
    return dict(first=first["summary"], second=second["summary"], unique=len(unique),
                dated=len(unique)-len(unknown), update_only=len(unknown), older_than_week=len(older),
                conflicting_date=len(review), dated_within_week=len(recent))


def audit_wires():
    receipts = [read("wire/" + key + ".json") for key in ("PRDirectory", "PRTerms", "GlobeDirectory")]
    assert [r["status"] for r in receipts] == [200,200,403]
    assert all(r["started"] <= r["seen"] for r in receipts)
    assert all(a["seen"] < b["started"] for a,b in zip(receipts,receipts[1:]))
    result = read("wire/Eligibility.json")
    assert not any(p["eligible"] for p in result["publishers"])
    assert all(result[k] == 0 for k in ("orders","wire_feed_requests","observed_releases","verified_releases","stock_links"))
    inventory = (HERE.parents[1] / "world33/operator/Listings.json").read_bytes()
    assert sha256(inventory).hexdigest() == "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
    return result


def check():
    if not __debug__:
        raise RuntimeError("Run without Python optimization.")
    roster = read("Owners.json")
    assert len(roster) == 3 and all((HERE / r["file"]).is_file() for r in roster)
    checks = ("barriers/check.py","critic/check.py","critic/revised.py",
              "barriers/second/check.py","critic/second/check.py","critic/second/reader.py",
              "barriers/wire/check.py","critic/wire/check.py")
    return dict(research_only=True, realtime=False, orders=0, issuers=audit_issuers(),
                wire=audit_wires(), independent={f:module(f)["check"]() for f in checks})


if __name__ == "__main__":
    result = check()
    assert json.loads(json.dumps(result,allow_nan=False)) == json.loads((HERE/"Result.json").read_bytes())
    print("Verified offline. 88 issuer URLs, 68 dated, 1 date conflict, 20 update-only, 0 clear in seven days, 0 newswire releases.")
