"""Offline SEC event coverage. Use only the adjusted CSV header and date prefixes."""
from bisect import bisect_right
from collections import Counter
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
import csv
import json
import re

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PINS = {
    "news33/Contract.md": "5898ce17d7cc6182f4a4074c0b27c0ad85b4464c8182afe05dddd98874fa7f73",
    "news33/ideas/Plan.md": "3684804402a4cf5bc6e31249d480586cd1fff4b18e829a578b1087ca7e231fcc",
    "world33/sector/source.json": "8c9357d07dfeea1949d0ea765b31fbf4e695dac47858f9c3f6086608c455184f",
    "world33/sector/Archive.json": "0a307a9125ae4d02050cf7b57cbe231848510e2a1f02b4c7b9aec82aee434ed0",
    "world33/sector/sub.csv": "fadeff141e635208e13de3357bfb8549b91ebd5df1b7204268f30d7bfac89580",
    "world33/operator/Listings.json": "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21",
    "multi_asset/Adjusted.csv": "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
}
PANEL = {"COST": ("XNAS", None), "GOOGL": ("XNAS","0001652044"), "JNJ": ("NYSE","0000200406"),
         "JPM": ("NYSE","0000019617"), "KO": ("NYSE","0000021344"), "NVDA": ("XNAS","0001045810"),
         "WMT": ("XNAS","0000104169"), "XOM": ("NYSE","0002115436")}


def read(path):
    data = (LAB/path).read_bytes()
    if sha256(data).hexdigest() != PINS[path]:
        raise ValueError("Changed source " + path)
    return json.loads(data) if path.endswith(".json") else data


def counts(rows):
    return dict(rows=len(rows), accessions=len({r["adsh"] for r in rows}),
                issuers=len({r["cik"] for r in rows}), forms=len({r["form"] for r in rows}),
                filing_dates=len({r["filed"] for r in rows}),
                issuer_date=len({(r["cik"], r["filed"]) for r in rows}),
                issuer_period=len({(r["cik"], r["period"]) for r in rows}))


def check():
    if not __debug__:
        raise RuntimeError("Run without optimization")
    read("news33/Contract.md")
    read("news33/ideas/Plan.md")
    meta, archive = read("world33/sector/source.json"), read("world33/sector/Archive.json")
    assert meta["archive"] == archive and archive["result"] == "received"
    assert meta["retrieved_utc"] == archive["retrieved_utc"] == "2026-12-30T15:40:12Z"
    receipt = datetime.fromisoformat(archive["retrieved_utc"]).date()
    for filename in ("Archive.json", "sub.csv"):
        assert meta["hashes"][filename] == PINS["world33/sector/"+filename]
    raw = list(csv.DictReader(read("world33/sector/sub.csv").decode("ascii").splitlines()))
    totals = meta["sub"]
    assert totals["retained"] == len(raw) and totals["sub"]-len(raw) == totals["outside_population"]
    unique = {}
    for r in raw:
        assert re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",r["adsh"])
        assert re.fullmatch(r"[1-9][0-9]{0,9}",r["cik"])
        assert date(2026,7,1) <= date.fromisoformat(r["filed"]) <= date(2026,9,30)
        assert unique.setdefault(r["adsh"],r) == r, "Conflicting accession"
    originals = [r for r in unique.values() if r["form"]=="10-Q"]
    events = {}
    for r in sorted(originals, key=lambda r:(r["filed"],r["adsh"])):
        events.setdefault((int(r["cik"]),date.fromisoformat(r["period"])),r)
    primary = list(events.values())

    # The raw bytes are hashed once. No numeric column is split or parsed.
    rows = iter(read("multi_asset/Adjusted.csv").splitlines())
    header = next(rows).decode("ascii").split(",")
    assert header[0]=="Date" and len(header)==len(set(header))==25 and set(PANEL)|{"SPY"} <= set(header)
    days = []
    for line in rows:
        assert line[10:11] == b","
        d = date.fromisoformat(line[:10].decode("ascii"))
        assert d.weekday() < 5 and (not days or d>days[-1])
        days.append(d)
    assert len(days)==2902 and days[-1]<receipt

    def calendar(records, respect_receipt):
        # The fifth session AFTER entry is index entry + 5.
        indices = [bisect_right(days, max(date.fromisoformat(r["filed"]),
                                          receipt if respect_receipt else date.min)) for r in records]
        starts = sum(i<len(days) for i in indices)
        spans = sum(i+5<len(days) for i in indices)
        return dict(events=len(records), entry=starts, full_span=spans,
                    missing_entry=len(records)-starts, short_after_entry=starts-spans,
                    missing_outcome=len(records)-spans)

    current = read("world33/operator/Listings.json")
    linked = {}
    for symbol,(venue,cik) in PANEL.items():
        identifier = None if cik is None else "sec:cik:"+cik
        row, = [x for x in current["rows"] if (x["country"],x["venue"],x["symbol"])==("US",venue,symbol)]
        assert row["issuer_id"] == identifier and row["source"] == "us_directory"
        if identifier is not None:
            assert identifier not in linked
            linked[identifier] = symbol
    tentative = [r for r in primary if "sec:cik:"+r["cik"].zfill(10) in linked]
    mapped = {linked["sec:cik:"+r["cik"].zfill(10)]:date.fromisoformat(r["filed"]).isoformat() for r in tentative}
    assert len(mapped)==len(tentative)==6 and min(mapped.values())>days[-1].isoformat()
    by_date = calendar(primary,False)
    by_receipt = calendar(primary,True)
    assert by_date["entry"]==63 and by_date["full_span"]==35 and by_receipt["entry"]==0
    return dict(pins=PINS, source_population=totals, omitted_form_mix=None, raw=counts(raw),
                form_counts=dict(sorted(Counter(r["form"] for r in raw).items())),
                duplicate_accessions=len(raw)-len(unique), originals=counts(originals), primary=counts(primary),
                duplicate_original_periods=len(originals)-len(primary),
                calendar=dict(sessions=len(days),start=str(days[0]),end=str(days[-1])),
                filing_day_only=by_date, first_receipt_utc=meta["retrieved_utc"], known_at_time=by_receipt,
                inventory_utc=current["generated_utc"], diagnostic_filed_dates=mapped, missing_identifier=["COST"],
                no_original_for_current_cik=sorted(set(linked.values())-mapped.keys()),
                diagnostic_filing_day_only=calendar(tentative,False), diagnostic_known_at_time=calendar(tentative,True),
                verified_historical_links=0, scored=0)


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE/"Coverage.json").read_bytes()):
        raise SystemExit("Coverage differs")
    print("PASS", result["filing_day_only"], result["known_at_time"])
