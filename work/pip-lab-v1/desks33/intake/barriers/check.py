"""Offline audit of issuer, host, source and whole reference-set boundaries."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
GROUPS = {"costs": 2, "dataset": 9, "execution": 2, "opportunity": 5, "robustness": 6}
KEY = ("country", "venue", "symbol", "instrument_id")
INVENTORY = "world33/operator/Listings.json"
SOURCES = {
    # Host, exact source label, authorized local symbols, observed categories.
    "Federal Reserve": ("www.federalreserve.gov", "Federal Reserve", "", "macro"),
    "Bank of Israel": ("www.boi.org.il", "Bank of Israel", "", "macro"),
    "Apple Inc.": ("www.apple.com", "Apple Newsroom", "US:XNAS:AAPL", "deal operations"),
    "Amazon.com, Inc.": ("press.aboutamazon.com", "Amazon Press Center", "US:XNAS:AMZN", "deal operations"),
    "Advanced Micro Devices, Inc.": ("ir.amd.com", "AMD investor relations", "US:XNAS:AMD", "deal operations"),
    "NVIDIA Corporation": ("nvidianews.nvidia.com", "NVIDIA Newsroom", "US:XNAS:NVDA", "earnings"),
    "Alphabet Inc.": ("s206.q4cdn.com", "Alphabet investor relations PDF", "US:XNAS:GOOG US:XNAS:GOOGL", "earnings"),
    "Microsoft Corporation": ("www.microsoft.com", "Microsoft investor relations", "US:XNAS:MSFT", "earnings"),
    "Bank Leumi Le-Israel B.M.": ("www.leumi.co.il", "Issuer investor relations", "IL:XTAE:LUMI", "capital earnings"),
    "Teva Pharmaceutical Industries Ltd.": ("ir.tevapharm.com", "Issuer investor relations", "IL:XTAE:TEVA US:NYSE:TEVA", "operations"),
    "Tower Semiconductor Ltd.": ("towersemi.com", "Issuer investor relations", "IL:XTAE:TSEM US:XNAS:TSEM", "earnings operations"),
}
for _symbol, _issuer in (("ONCY", "Oncolytics Biotech Inc."), ("LGHL", "Lion Group Holding Ltd.")):
    SOURCES[_issuer] = ("www.nasdaqtrader.com", "Nasdaq Trader halt RSS, historical item witnessed once",
                        "US:XNAS:" + _symbol, "halt")
for _symbol, _issuer in (("TULP", "Bloomia Holdings, Inc."), ("ALMU", "Aeluma, Inc."),
                         ("ABAT", "American Battery Technology Company"), ("AMST", "Amesite Inc."),
                         ("QNME", "Quanome Technologies, Inc."), ("RAVE", "Rave Restaurant Group, Inc.")):
    SOURCES[_issuer] = ("www.sec.gov", "SEC Financial Statement Data Sets, 2026 Q3",
                        "US:XNAS:" + _symbol, "filing")
REVIEW_HOSTS = {"www.apple.com", "press.aboutamazon.com", "ir.amd.com", "nvidianews.nvidia.com",
                "www.microsoft.com", "www.leumi.co.il", "ir.tevapharm.com", "towersemi.com"}


def _load():
    pins = json.loads((LAB / "desks33/operator/Inputs.json").read_bytes())

    def read(path):
        b = (LAB / path).read_bytes()
        assert sha256(b).hexdigest() == pins[path]
        return json.loads(b)

    events = []
    for group, count in GROUPS.items():
        batch = read(f"news33/{group}/Events.json")
        assert len(batch) == count
        events.extend(batch)
    snapshot = read(INVENTORY)
    assert snapshot["generated_utc"] == "2026-12-30T15:44:27Z"
    index = {}
    for row in snapshot["rows"]:
        if row["country"] in ("IL", "US"):
            k = ":".join(row[f] for f in KEY[:3])
            assert k not in index
            index[k] = row
    return events, index


def _ref(row):
    key = "issuer_id" if row["country"] == "US" else "figi"
    return {k: row[k] for k in KEY[:3]} | {"instrument_id": row[key]}


def _audit(events, index):
    urls, hosts, labels, cats = (defaultdict(set) for _ in range(4))
    scopes, kinds = Counter(), Counter()
    references = []
    assert len(events) == len({e["id"] for e in events}) == 24
    for e in events:
        issuer = e["issuer"]
        host, source, slots, categories = SOURCES[issuer]
        url = urlsplit(e["url"])
        assert url.scheme == "https" and url.netloc == host and e["source"] == source
        assert e["category"] in categories.split()
        assert len(slots.split()) == len(e["listings"])
        expected = []
        for key in slots.split():
            row = index[key]
            assert not row["timing"].startswith("Historical")
            ref = _ref(row)
            assert ref["instrument_id"] and ref in e["listings"]
            expected.append(ref)
            references.append(tuple(ref[f] for f in KEY))
            kinds[row["kind"]] += 1
        urls[e["url"]].add(issuer)
        hosts[host].add(issuer)
        labels[source].add(issuer)
        cats[issuer].add(e["category"])
        scopes["+".join(sorted({r["country"] for r in expected})) or "macro"] += 1
    assert {k: sorted(v) for k, v in cats.items()} == {k: sorted(v[-1].split()) for k, v in SOURCES.items()}
    assert scopes == {"US": 17, "IL": 2, "IL+US": 3, "macro": 2}
    assert kinds == {"common": 23, "unknown": 2, "adr": 1}
    assert (len(hosts), len(labels), len(urls), len(references), len(set(references))) == (13, 11, 18, 26, 20)
    shared = {urlsplit(u).netloc: len(v) for u, v in urls.items() if len(v) > 1}
    assert shared == {"www.sec.gov": 6, "www.nasdaqtrader.com": 2}
    assert {k: len(v) for k,v in hosts.items() if len(v) > 1} == shared
    assert len(labels["Issuer investor relations"]) == 3
    assert index["IL:XTAE:AMD"]["figi"] == "BBG0128Y7J20"
    assert index["US:XNAS:AMD"]["issuer_id"] == "sec:cik:0000002488"
    assert index["US:XNAS:GOOG"]["issuer_id"] == index["US:XNAS:GOOGL"]["issuer_id"]
    return dict(observed=len(events), sources=GROUPS.copy(), issuer_labels=len(cats),
                unique_hosts=len(hosts), source_labels=len(labels), unique_urls=len(urls),
                shared_url_issuers=shared, categories=dict(Counter(e["category"] for e in events)),
                scopes=dict(scopes), references=len(references), distinct_references=len(set(references)),
                reference_kinds=dict(kinds), multi=sum(len(e["listings"]) > 1 for e in events),
                explicit_times=sum(e["published_utc"] is not None for e in events))


def _candidate(e, tag, **changes):
    # These artificial local paths are never opened. No stored event changes.
    return e | dict(id="scope-" + tag, url="https://" + urlsplit(e["url"]).netloc + "/scope-" + tag,
                    headline="Scope control " + tag, fact="Synthetic association test " + tag,
                    watch="Check the source association", published_date="2026-12-30",
                    published_utc=None, seen_utc="2026-12-30T16:10:00Z", related_date=None) | changes


def _probe(ingest, events, index):
    def encode(records):
        return json.dumps(records, ensure_ascii=False).encode("utf-8")

    prior = encode(events)
    cutoff = "2026-12-30T16:11:00Z"
    baseline = ingest(prior, encode([]), cutoff)
    observed = [_candidate(e, str(n)) for n, e in enumerate(events)]
    by_id = {e["id"]: e for e in events}
    teva, tower = by_id["il-teva-20261215"], by_id["il-tsem-20261103"]
    amd, apple = by_id["us-amd-hpe-20261202"], by_id["us-aapl-houston-assembly-20261215"]
    wrong = [
        _candidate(teva, "tower-host", url="https://towersemi.com/scope-mismatch"),
        _candidate(teva, "tower-name", issuer=tower["issuer"]),
        _candidate(teva, "tower-refs", listings=tower["listings"]),
        _candidate(amd, "israel", listings=[_ref(index["IL:XTAE:AMD"])]),
        _candidate(amd, "extra", listings=amd["listings"] + [_ref(index["IL:XTAE:AMD"])]),
        _candidate(amd, "different-label", source=apple["source"]),
        _candidate(apple, "different-issuer", issuer="Independent Counterexample Ltd."),
        _candidate(apple, "old", published_date="2026-09-01"),
        _candidate(apple, "unlisted-host", url="https://news.example.org/scope-alternate"),
    ]
    for symbol, event in (("teva", teva), ("tower", tower)):
        for i, r in enumerate(event["listings"]):
            wrong.append(_candidate(event, f"{symbol}-leg-{i}", listings=[r]))
    reordered = [_candidate(e, f"reverse-{i}", listings=e["listings"][::-1]) for i, e in enumerate((teva, tower))]
    review = {e["id"] for e in observed if urlsplit(e["url"]).netloc in REVIEW_HOSTS}
    assert len(review) == 13
    for batch, expected in ((observed, review), (wrong + reordered, {e["id"] for e in reordered})):
        result = ingest(prior, encode(batch), cutoff)
        assert result["prior"] == events and result["prior_timeline"] == baseline["prior_timeline"]
        proposal = result["proposed_timeline"]
        assert [p for p in proposal if p["id"] not in expected] == baseline["prior_timeline"]
        assert {p["id"] for p in proposal} == {e["id"] for e in events} | expected
        assert len(proposal) == len(events) + len(expected)
        assert not result["duplicates"]
        assert {x["id"] for x in result["review"]} == expected
        assert {x["id"] for x in result["leads"]} == {e["id"] for e in batch} - expected
        assert len(result["review"]) + len(result["leads"]) == len(batch)
        reasons = {x["id"]: x["reason"] for x in result["leads"]}
        assert all(x["reason"] == "manual_review_required" for x in result["review"])
        if batch is observed:
            assert reasons == {e["id"]: ("context_only" if not e["listings"] else "shared_host")
                               for e in observed if e["id"] not in expected}
        else:
            assert reasons == {e["id"]: ("older_than_90_days" if e["id"] == "scope-old" else "scope_unrecognized")
                               for e in wrong}
        for item in result["review"] + result["leads"]:
            assert item["reason"] and "https://" not in json.dumps(item)
    return dict(new_path_review=len(review), new_path_leads=len(observed)-len(review),
                mismatches_to_leads=len(wrong), reordered_review=len(reordered))


def check():
    events, index = _load()
    counts = _audit(events, index)
    ingest = run_path(str(HERE.parent / "intake.py"))["ingest"]
    return counts | {"synthetic": _probe(ingest, events, index)}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
