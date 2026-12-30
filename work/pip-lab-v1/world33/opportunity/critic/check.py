"""Offline independent checks for the Tel Aviv adapter. No requests or output files."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

TEAM = Path(__file__).resolve().parent.parent
RECEIPT_SHA = "a50c072fdea731a8acf0caa6e9fe76afffa3678db6f1c9f2c5a8eeb28810963d"


def unique(pairs):
    out = dict(pairs)
    assert len(out) == len(pairs), "Duplicate JSON field"
    return out


def invalid_number(_):
    raise AssertionError("Non-finite number")


def decode(raw):
    return json.loads(raw,object_pairs_hook=unique,parse_constant=invalid_number)


def figi(value):
    assert type(value) is str and re.fullmatch(r"BBG[0-9B-DF-HJ-NP-TV-Z]{8}[0-9]",value)
    # Bloomberg's FIGI modulus-ten check. Double positions 2,4,...,10 in the body.
    total = int(value[-1])
    for i,x in enumerate(value[:-1],1):
        product = int(x,36) * (2 if i%2==0 else 1)
        total += product//10 + product%10
    assert total%10==0
    return value


def listing(x):
    assert x.get("micCode","XTAE")=="XTAE"
    assert (x["exchCode"],x["marketSector"],x["securityType"],x["securityType2"]) == (
        "IT","Equity","Common Stock","Common Stock")
    for k in ("name","ticker"):
        assert type(x[k]) is str and x[k] and x[k]==x[k].strip() and x[k].isprintable()
    keys = [figi(x[k]) for k in ("figi","compositeFIGI","shareClassFIGI")]
    assert keys[2] not in keys[:2]
    return keys[0]


def evidence(folder):
    raw = (folder/"receipt.json").read_bytes()
    assert sha256(raw).hexdigest()==RECEIPT_SHA
    manifest = decode(raw)
    assert manifest["source"]=="openfigi_xtae" and manifest["query"] == dict(
        micCode="XTAE", marketSecDes="Equity", securityType="Common Stock",includeUnlistedEquities=False)
    assert manifest["query"]["includeUnlistedEquities"] is False
    pages = manifest["pages"]
    assert manifest["stop"]=="end" and len(pages)==manifest["calls"]
    assert sorted(x.name for x in folder.glob("page-*.json"))==[p["file"] for p in pages]
    rows, times, totals = [],[],set()
    for i,p in enumerate(pages,1):
        assert p["file"] == f"page-{i:02d}.json"
        data = (folder/p["file"]).read_bytes()
        assert sha256(data).hexdigest()==p["stored_sha256"]
        assert re.fullmatch(r"[0-9a-f]{64}",p["response_sha256"])
        page = decode(data)
        assert set(page)=={"data","more","total"} and page["more"] is (i<len(pages))
        assert type(page["data"]) is list and 1<=len(page["data"])==p["records"]<=100
        assert type(page["total"]) is int and page["total"]==p["total"]
        totals.add(page["total"])
        rows.extend(page["data"])
        times.append(datetime.fromisoformat(p["received_utc"]))
    assert totals=={len(rows)} and times==sorted(times)
    assert all(t.utcoffset()==timedelta(0) for t in times)
    assert datetime.fromisoformat(manifest["started_utc"])<=times[0]<=times[-1]<=datetime.fromisoformat(
        manifest["retrieved_utc"])
    indexed = {listing(x):x for x in rows}
    assert len(indexed)==len(rows)
    return indexed,manifest


def receipt(folder):
    note = decode((folder/"source.json").read_bytes().decode("utf-8"))
    raw = (folder/"rows.jsonl").read_bytes()
    rows = [decode(line) for line in raw.decode("utf-8").splitlines()]
    assert type(note["rows"]) is int and note["rows"]==len(rows)
    assert note["status"]=="partial" and note["limitations"]
    assert re.fullmatch(r"[a-z0-9_-]+",note["source"])
    assert type(note["sources"]) is list and note["sources"]
    for url in note["sources"]:
        parts = urlsplit(url)
        assert parts.scheme=="https" and parts.hostname and not parts.username and not parts.password
    assert datetime.fromisoformat(note["retrieved_utc"]).utcoffset()==timedelta(0)
    assert note["asof"] is None
    assert note["scope"] and note["terms"] and note["units"]
    assert type(note["limitations"]) is list and type(note["hashes"]) is dict
    return note,rows,sha256(raw).hexdigest()


def compare(y,original):
    expected = dict(source="openfigi_xtae",country="IL",venue="XTAE",kind="common",
                    name=original["name"],symbol=original["ticker"],figi=original["figi"],
                    shareclass_figi=original["shareClassFIGI"],composite_figi=original["compositeFIGI"],
                    exch_code=original["exchCode"],price_kind="none",currency=None,
                    asof=None,price=None,prior=None,volume=None,prior_asof=None,sector=None,
                    isin=None,issuer_id=None,dual_listed=None)
    assert y==expected


def challenge(row,original,aggregate):
    cases = [
        dict(figi=aggregate["figi"]),dict(name=aggregate["name"]),dict(symbol=""),
        dict(exch_code="IL"),dict(price="0.01"),dict(volume=0),dict(prior="1"),
        dict(currency="ILS"),dict(dual_listed=False),dict(asof="2026-12-30"),
    ]
    for change in cases:
        try:
            compare(row|change,original)
        except AssertionError:
            continue
        raise AssertionError("Altered record accepted")
    return len(cases)


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    raw,manifest = evidence(TEAM/"first/evidence")
    aggregates = {k:v for k,v in raw.items() if k==v["compositeFIGI"]}
    book = {k:v for k,v in raw.items() if k!=v["compositeFIGI"]}
    assert len(raw)==539 and len(book)==537 and len(aggregates)==2
    assert {x["ticker"] for x in aggregates.values()}=={"DLAS","MUTG"}
    children = {x["compositeFIGI"]:x for x in book.values()}
    assert len(children)==len(book)
    for key,aggregate in aggregates.items():
        child = children[key]
        assert all(child[k]==aggregate[k] for k in ("ticker","shareClassFIGI"))
        assert (child["name"]!=aggregate["name"])==(child["ticker"]=="DLAS")
    note,rows,digest = receipt(TEAM/"first")
    assert note["source"]=="openfigi_xtae"
    assert note["sources"][0]=="https://api.openfigi.com/v3/filter"
    assert all(note[k]==manifest[k] for k in ("calls","query","started_utc","retrieved_utc","stop"))
    assert note["observed_records"]==len(raw) and note["reported_totals"]==[len(raw)]
    assert note["pages"]==len(manifest["pages"])==6
    assert note["excluded"]=={"ambiguous_hierarchy":len(aggregates)}
    hashes = {"evidence/"+p["file"]:p["stored_sha256"] for p in manifest["pages"]}
    assert note["hashes"]==hashes|{"evidence/receipt.json":RECEIPT_SHA,"rows.jsonl":digest}
    assert len(rows)==len(book) and {r["figi"] for r in rows}==set(book)
    for y in rows:
        compare(y,book[y["figi"]])
    case = next(r for r in rows if r["symbol"]=="DLAS")
    trials = challenge(case,book[case["figi"]],aggregates[case["composite_figi"]])
    def distinct(field):
        return len({r[field] for r in rows})
    assert all(distinct(k)==len(book) for k in ("symbol","shareclass_figi","composite_figi"))
    assert sum("-" in r["symbol"] for r in rows)==4
    return dict(pages=note["pages"], raw=len(raw), self_composites=len(aggregates),
                rows=len(rows), venue_figis=distinct("figi"), tickers=distinct("symbol"),
                names=distinct("name"), composites=distinct("composite_figi"),
                share_classes=distinct("shareclass_figi"), prices=0, volume=0,
                hyphenated=4, rejected_mutations=trials, rows_sha256=digest)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
