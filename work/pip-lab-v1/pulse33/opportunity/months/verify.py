"""Reconcile retained identifier evidence only. No outside reads or writes."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
IR = LAB / "news33/opportunity"
FIGI = LAB / "world33/opportunity/first/evidence"
KEY = {"country": "IL", "venue": "XTAE", "symbol": "LUMI"}
VENUE = "BBG000BXB0V7"
RELEASE = "https://www.leumi.co.il/en/node/2832"
FILING = "https://www.leumi.co.il/leumi-hebrew/s3fs-public/newsite/immediatereports/30.12.26__acc_.pdf"


def read(path, digest):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == digest, path
    return json.loads(data)


def run():
    source = read(FIGI / "receipt.json", "a50c072fdea731a8acf0caa6e9fe76afffa3678db6f1c9f2c5a8eeb28810963d")
    assert source["query"]["micCode"] == KEY["venue"]
    page = source["pages"][0]
    raw = read(FIGI / "page-01.json", page["stored_sha256"])["data"]
    item, = [r for r in raw if r["figi"] == VENUE]
    assert item["exchCode"] == "IT" and item["ticker"] == "LUMI"
    assert item["securityType"] == item["securityType2"] == "Common Stock"
    rows = read(LAB / "world33/operator/Listings.json",
                "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21")["rows"]
    listing, = [r for r in rows if r.items() >= KEY.items()]
    assert listing["name"] == item["name"] == "BANK LEUMI LE-ISRAEL"
    assert listing["figi"] == VENUE and listing["kind"] == "common"
    assert listing["composite_figi"] == item["compositeFIGI"] == "BBG000BXB0P4"
    assert listing["shareclass_figi"] == item["shareClassFIGI"] == "BBG001S79ZS4"
    unknown = ("issuer_id", "isin", "currency", "asof", "price", "prior", "prior_asof", "volume")
    assert all(listing[k] is None for k in unknown)

    events = read(IR / "Events.json", "1c7b0c2c76c4a4e388fbb76edd447d925d809dc3dca775d688c0942c41dcb1b2")
    links = read(IR / "Associations.json", "4fb443062e1195b0750206eb36b8e9164a0c3a290db7bb1e5ca47732476c388f")
    observed = {}
    for suffix, url, date, seen in (("20261117", RELEASE, "2026-11-17", "16:05:18"),
                                    ("20261230", FILING, "2026-12-30", "16:05:31")):
        event, = [e for e in events if e["id"] == "il-lumi-" + suffix]
        link, = [l for l in links if l["id"] == event["id"]]
        basis, = link["evidence"]
        assert event["issuer"] == "Bank Leumi Le-Israel B.M."
        assert event["listings"] == [dict(KEY, instrument_id=VENUE)]
        assert link["issuer_url"] == event["url"] == url
        assert basis.items() >= KEY.items() and basis["url"] == RELEASE
        assert "TASE LUMI" in basis["basis"] and "ordinary share 604611" in basis["basis"]
        assert event["published_date"] == date and event["published_utc"] is None
        assert event["seen_utc"] == f"2026-12-30T{seen}Z"
        observed[event["id"]] = event["seen_utc"]
    assert event["related_date"] == "2026-12-29" and event["category"] == "capital"
    proof = (IR / "months/proof.md").read_text(encoding="utf-8")
    assert all(s in proof for s in (FILING, RELEASE, "ordinary share 604611", "2026-01-116014"))

    local = [r for r in rows if r["country"] == "IL"]
    duplicates = {r["symbol"] for r in local} & {r["symbol"] for r in rows if r["country"] != "IL"}
    issuers = defaultdict(set)
    for r in rows:
        if r["issuer_id"] and r["venue"]:
            issuers[r["issuer_id"]].add((r["venue"], r["symbol"]))
    multi = sum(len(keys) > 1 for keys in issuers.values())
    assert len(local) == 537 and all(r["venue"] == "XTAE" and r["issuer_id"] is None for r in local)
    assert (len(duplicates), multi) == (96, 815) and "LUMI" not in duplicates
    return dict(**KEY, name=listing["name"], figi=VENUE, security_number="604611",
                source="issuer filing review", archived_filing_verified=False,
                issuer_id=None, quote=None, published_utc=None, seen_utc=observed,
                il_rows=len(local), cross_market_symbols=len(duplicates), multi_listing_issuer_ids=multi)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
