"""Offline inventory check plus a separate check of any supplied event arrays."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE.parents[1] / "world33/operator/Listings.json"
DIGEST = "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
PREVIOUS = "9c70136a73ec65a454476b5e4bfa37f408607417dbcee680b22a6c20beb83d25"
FIELDS = ("country", "venue", "symbol", "instrument_id")


def local(name):
    return run_path(str(HERE/name))


def inventory():
    raw = SNAPSHOT.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Inventory changed. Reconcile separately.")
    data = json.loads(raw)
    assert data["generated_utc"] == "2026-12-30T15:44:27Z" and data["mode"] == "observed"
    assert len(data["rows"]) == 11624
    return data["rows"]


def check():
    owners = json.loads((HERE/"Owners.json").read_bytes())
    assert len(owners) == 3 and len({x["id"] for x in owners}) == 3
    assert all((HERE/o["file"]).is_file() for o in owners)
    assert sha256((HERE/"first/identity.py").read_bytes()).hexdigest() == PREVIOUS
    rows = inventory()
    api = local("identity.py")
    amd = [("IL", "XTAE", "AMD", "BBG0128Y7J20"),
           ("US", "XNAS", "AMD", "sec:cik:0000002488")]
    google = [("US", "XNAS", symbol, "sec:cik:0001652044") for symbol in ("GOOG","GOOGL")]
    for group in (amd, google):
        for requested in (group[:1],group[1:],group[::-1]):
            event = dict(category="filing", listings=[dict(zip(FIELDS,k)) for k in requested])
            assert api["resolve"](event, rows) == sorted(requested)
            assert api["resolve"](event, rows[::-1]) == sorted(requested)
            desc = api["describe"](event, rows)
            assert all(not o["active_verified"] for o in desc)
            assert [o["kind_uncertain"] for o in desc] == [k[2]=="GOOG" for k in sorted(requested)]
    assert not api["resolve"](dict(category="macro", listings=[]), rows)
    return dict(scope="offline identity only", snapshot_sha256=DIGEST,
                resolver_sha256=sha256((HERE/"identity.py").read_bytes()).hexdigest(),
                controls=dict(exact_forward_reverse=12, context=1),
                coverage=local("barriers/check.py")["check"](),
                challenge=local("critic/check.py")["check"]())


def check_events(paths):
    """Inspect only the specified source arrays, without approving their facts."""
    rows = inventory()
    resolve = local("identity.py")["resolve"]
    sources, ids, attachments = {}, set(), set()
    counts = Counter()
    for path in sorted(paths):
        raw = path.read_bytes()
        events = json.loads(raw)
        assert type(events) is list
        name = path.parent.name
        assert name not in sources
        sources[name] = dict(sha256=sha256(raw).hexdigest(), objects=len(events))
        for event in events:
            eid = event["id"]
            if type(eid) is not str or not eid or eid in ids:
                raise ValueError("Duplicate or invalid event id")
            ids.add(eid)
            try:
                keys = resolve(event, rows)
            except ValueError as exc:
                raise ValueError(f"Check listing references for {name}/{eid}") from exc
            assert keys == sorted(tuple(x[f] for f in FIELDS) for x in event["listings"])
            counts["company_events" if keys else "context_events"] += 1
            for key in keys:
                assert (eid, key) not in attachments
                attachments.add((eid, key))
                counts[key[0]] += 1
    return dict(source_arrays=sources, objects=len(ids), associations=len(attachments),
                unique_scoped_listings=len({k for _,k in attachments}), counts=dict(counts))


if __name__ == "__main__":
    result = check()
    frozen = json.loads((HERE/"Result.json").read_bytes())
    if json.loads(json.dumps(result)) != frozen:
        raise ValueError("Identity result changed")
    print(json.dumps(dict(snapshot=DIGEST, resolver=result["resolver_sha256"],
                          independently_checked=2, mapped_reference_controls=result["coverage"]["matched"])))
