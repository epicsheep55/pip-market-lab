"""Independent fixed roster and scheduled windows. No price, roster or clock input."""
import ast
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path


LAB = Path(__file__).resolve().parents[3]
DECISION = "2026-12-30T16:10:00Z"
REVIEW = "1099a5f31eeaafc0ca0966ea57664397cc938e166218fedc8b4adcf8d9499736"
INPUTS = "43a909e7a1f22ce2aab9dadde5c78d9eb026c8456aa6ee0dc11f7ff7cd7d94c7"
SCANNER = "6eacc0e0878905b6c79c232ab84f8ef9465ad47cc51f4acbf499d668f0be17ba"
SLOT = ("country", "venue", "symbol")
EXPECTED = {
    "IL": ("2026-12-31T07:59:00Z", "2026-12-31T15:30:00Z",
           "2027-01-01T07:59:00Z", "2027-01-01T11:50:00Z", "2027-01-04T15:30:00Z"),
    "US": ("2026-12-31T14:30:00Z", "2026-12-31T21:00:00Z",
           "2027-01-04T14:30:00Z", "2027-01-04T21:00:00Z", "2027-01-05T21:00:00Z"),
}


def _read(path, digest):
    data = (LAB / path).read_bytes()
    assert sha256(data).hexdigest() == digest, path
    return data


def _pins(tree):
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(v, ast.Name) and v.id == "PINS" for v in n.targets))


def _source():
    # Follow the scanner's dependency pins. Run only the static identity branch.
    scan = ast.parse(_read("world33/operator/scan.py", SCANNER))
    name = "year_turn/importer.py"
    reader = ast.parse(_read("world33/" + name, _pins(scan)[name]))
    fn = next(n for n in reader.body if isinstance(n, ast.FunctionDef) and n.name == "_identity")
    env = {"re": re}
    exec(compile(ast.Module([fn], type_ignores=[]), name, "exec"), env)
    clock = "year_turn/sessions.py"
    _read("world33/" + clock, _pins(reader)[clock])
    return env["_identity"], run_path(str(LAB / "world33" / clock))


def _iso(value, micros=0):
    return (datetime.fromisoformat(value) + timedelta(microseconds=micros)).isoformat().replace("+00:00", "Z")


def _windows(window, clock):
    result = {}
    for country, (start1, end1, start2, end2, expiry) in EXPECTED.items():
        a = window(country, DECISION)
        b = window(country, a["end_utc"])
        displaced = window(country, b["end_utc"])
        assert tuple([a["start_utc"], a["end_utc"], b["start_utc"], b["end_utc"],
                      displaced["end_utc"]]) == EXPECTED[country]
        assert a["session_kind"] == "standard"
        assert b["session_kind"] == ("friday" if country == "IL" else "standard")
        assert window(country, _iso(start1, -1)) == a and window(country, start1) == b
        assert window(country, _iso(start2, -1)) == b and window(country, start2) == displaced
        for w in (a, b, displaced):
            assert clock["session"](country, w["day"])["end_utc"] == w["end_utc"]
        assert clock["previous"](country, b["day"]) == a["day"]
        assert clock["latest"](country, _iso(expiry, -1)) == b["day"]
        assert clock["latest"](country, expiry) == displaced["day"]
        # The scheduler alone has no instrument, quote or execution authority.
        row = dict(country=country, venue="XTAE" if country == "IL" else "XNAS",
                   prior_asof=a["day"], asof=b["day"], price_kind="close")
        def assess(at, receipt, published=end2):
            return clock["assess"](row, at, retrieved_utc=receipt, feed_utc=published)["close_eligible"]
        after = _iso(end2, 1)
        assert assess(after, after) and assess(_iso(expiry, -1), after)
        assert not assess(after, end2) and not assess(after, after, _iso(end2, -1))
        assert not assess(expiry, after) and not assess(after, _iso(end2, 2))
        assert window(country, "2028-01-01T00:00:00Z")["status"] == "out_of_scope"
        assert window(country, None)["status"] == "invalid_time"
        result[country] = (a, b, expiry)
    assert clock["session"]("US", "2027-01-01") is None
    assert window("IL", "2027-10-08T05:00:00Z")["day"] == "2027-10-12"
    assert window("US", "2027-11-26T14:29:59Z")["session_kind"] == "early"
    assert window("TW", DECISION)["status"] == "unsupported_market"
    assert EXPECTED["IL"][-1] < EXPECTED["US"][3]
    return result


def expected():
    """One record for each listing, keeping the original stage even on missing data."""
    review = json.loads(_read("desks33/operator/StockReview.json", REVIEW))
    pins = json.loads(_read("desks33/operator/Inputs2.json", INPUTS))
    stock = "world33/operator/Listings.json"
    inventory = json.loads(_read(stock, pins[stock]))
    assert inventory["generated_utc"] < review["asof"] == DECISION and review["live_authority"] is False
    _read("desks33/windows/windows.py", pins["desks33/windows/windows.py"])
    window = run_path(str(LAB / "desks33/windows/windows.py"))["session_window"]
    identity, clock = _source()
    windows = _windows(window, clock)
    def slot(row):
        return tuple(row[k] for k in SLOT)
    catalog = {slot(r): r for r in inventory["rows"]}
    assert len(catalog) == len(inventory["rows"])
    refs = defaultdict(dict)
    events = {e["id"]: e for e in review["events"]}
    assert len(events) == len(review["events"]) == 24
    assert max(e["available_utc"] for e in events.values()) == "2026-12-30T16:07:04Z"
    for uid, e in events.items():
        assert e["seen_utc"] == e["available_utc"] <= DECISION and e["state"] == "current"
        assert (e["category"] == "macro") == (not e["listings"])
        for ref in e["listings"]:
            key = slot(ref)
            assert uid not in refs[key]
            refs[key][uid] = ref["instrument_id"]
    assert len(refs) == 20 and sum(map(len, refs.values())) == 26
    assert len({e["issuer"] for e in events.values() if e["listings"]}) == 17
    assert len(review["stocks"]) == len(refs) and {slot(r) for r in review["stocks"]} == set(refs)
    records = []
    for item in review["stocks"]:
        key = slot(item)
        country, venue, symbol = key
        row = catalog[key]
        docs = refs[key]
        assert set(item["documents"]) == docs.keys() and len(item["documents"]) == len(docs)
        assert {events[k]["issuer"] for k in docs} == {item["issuer"]}
        assert row["kind"] == item["kind"]
        instrument = row["issuer_id"] if country == "US" else row["figi"]
        assert instrument and set(docs.values()) == {instrument}
        assert item["first_considered_utc"] == DECISION
        assert item["research_only"] is True and item["ready_to_trade"] is False and item["orders"] == 0
        assert {"relative", "liquidity", "cost"} <= set(item["gaps"])
        latest = max(docs, key=lambda x: events[x]["published_date"])
        age = (date.fromisoformat(DECISION[:10]) - date.fromisoformat(events[latest]["published_date"])).days
        assert latest == item["latest"] and item["age"] == age
        blocks = set()
        if row["kind"] == "unknown":
            blocks.add("identity")
        if any(events[x]["category"] == "halt" for x in docs):
            blocks.update(("event", "status", "risk"))
        stage = "risk_hold" if blocks else "archive" if age >= 90 else "context" if age >= 7 else "investigate"
        assert set(item["blocks"]) == blocks and item["stage"] == stage
        assert {x["id"] for x in item["checks"] if x["state"] == "stop"} == blocks
        first, second, expiry = windows[country]
        assert first == item["session"]
        importer = identity(row)
        assert importer is None or importer == instrument
        records.append(dict(country=country, venue=venue, symbol=symbol, instrument_id=instrument,
                            stage=stage, held=bool(blocks), blocked=stage in ("archive", "risk_hold"),
                            importer_identity=bool(importer), cutoff=DECISION,
                            first=first.copy(), second=second.copy(), expires_utc=expiry))
    return records


def check():
    rows = expected()
    stages = Counter(r["stage"] for r in rows)
    assert stages == {"risk_hold": 4, "archive": 6, "context": 9, "investigate": 1}
    accepted = Counter(r["stage"] for r in rows if r["importer_identity"])
    assert accepted == {"risk_hold": 1, "archive": 4, "context": 9, "investigate": 1}
    held = {(r["venue"], r["symbol"]) for r in rows if r["held"]}
    assert held == {("NYSE", "TEVA"), ("XNAS", "LGHL"), ("XNAS", "ONCY"), ("XNAS", "GOOG")}
    assert {r["symbol"] for r in rows if r["blocked"] and r["importer_identity"]} == {
        "LGHL", "ABAT", "ALMU", "RAVE", "TULP"}
    assert len({r["instrument_id"] for r in rows}) == 19 and len({r["symbol"] for r in rows}) == 18
    return dict(denominator=len(rows), cutoff=DECISION, stages=dict(stages),
                venues=dict(Counter(r["venue"] for r in rows)), importer_only=dict(accepted),
                held=len(held), closed=sum(r["blocked"] for r in rows),
                unblocked=sum(not r["blocked"] for r in rows), observed_pairs=0,
                fixed_windows={c: dict(prior_end=v[1], current_end=v[3], expires_utc=v[4])
                               for c, v in EXPECTED.items()})


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
