"""Offline independent PIP-534 audit. Read only the authorized public extracts."""
import csv
from collections import Counter, defaultdict
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
SECTOR = HERE.parent
DATASET = SECTOR.parent / "dataset" / "first" / "rows.jsonl"
US_PIN = "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2"
SIC_PIN = "2935ae533fbe6ddd54ece6e258e01b2122a91b21e2c077a4321fcdd97517338e"
SUB_PIN = "fadeff141e635208e13de3357bfb8549b91ebd5df1b7204268f30d7bfac89580"
SCOPE_PIN = "c8f0ef77d61c895a17efecfc16d1444ec9590d2139192b07e24ccb70e2b55967"
SEC_HEADERS = tuple("adsh cik sic filed form period fy fp fye".split())
INCLUDED = {"common","reit","adr"}


def checked_text(path, digest):
    blob = path.read_bytes()
    assert hashlib.sha256(blob).hexdigest() == digest, path.name
    return blob.decode("utf-8-sig")


def read_us():
    listings = {}
    for line in checked_text(DATASET, US_PIN).splitlines():
        r = json.loads(line)
        key = r["venue"],r["symbol"]
        assert key not in listings and r["country"] == "US" and r["source"] == "us_directory"
        assert r["sector"] is None
        if r["issuer_id"] is not None:
            assert re.fullmatch(r"sec:cik:(?!0000000000)[0-9]{10}",r["issuer_id"])
        listings[key] = (r["issuer_id"],r["kind"])
    counts = Counter(cik for cik,kind in listings.values() if cik is not None)
    assert (len(listings),counts.total(),len(counts)) == (8852,7404,5882)
    assert sum(n>1 for n in counts.values()) == 815
    return listings


def valid_codes(codes):
    if (not isinstance(codes,list) or not codes or len(set(codes)) != len(codes)
            or any(not isinstance(x,str) or not re.fullmatch("[0-9]{4}",x) for x in codes)):
        raise ValueError("malformed SEC SIC reference")
    return frozenset(codes)


def collect(filings):
    """Require a clean Q3 extract before assigning any classifications."""
    accessions = set()
    grouped = defaultdict(list)
    for r in filings:
        if set(r) != set(SEC_HEADERS) or None in r.values():
            raise ValueError("malformed submission row")
        accession = r["adsh"]
        if (not re.fullmatch("[0-9]{10}-[0-9]{2}-[0-9]{6}",accession)
                or accession in accessions):
            raise ValueError("duplicate or invalid accession")
        accessions.add(accession)
        if not re.fullmatch("[0-9]{1,10}",r["cik"]) or not int(r["cik"]):
            raise ValueError("invalid primary filer")
        if not re.fullmatch("[0-9]{8}",r["filed"]):
            raise ValueError("invalid filed date format")
        filed = date.fromisoformat(r["filed"])
        if not date(2026,7,1) <= filed <= date(2026,9,30):
            raise ValueError("filing outside Q3")
        issuer = "sec:cik:" + r["cik"].zfill(10)
        grouped[issuer].append((filed.isoformat(),r["sic"]))
    return dict(grouped)


def industries(codes):
    # Enumerate allowed numerical prefixes once. Exceptional SEC labels override them.
    table = {}
    for lo, hi, label in (
        (1,9,"Agriculture, forestry and fishing"),
        (10,14,"Mining"),(15,17,"Construction"),(20,39,"Manufacturing"),
        (40,49,"Transport, communications and utilities"),
        (50,51,"Wholesale trade"),(52,59,"Retail trade"),
        (60,67,"Finance, insurance and real estate"),(70,89,"Services")):
        for code in codes:
            if lo*100 <= int(code) < (hi+1)*100:
                table[code] = label
    table.update({"6770":"Blank check","8880":"Depositary receipts",
                  "8888":"Foreign government","9721":"International affairs",
                  "9995":"Non-operating"})
    assert table.keys() == codes
    return table


def resolve(cik, filings, table):
    items = filings.get(cik,())
    result = dict(sic=None,sector=None,filed=None,issuer_filings=len(items))
    raw = {code for day,code in items}
    valid = {code.zfill(4) for code in raw if re.fullmatch("[0-9]{3,4}",code)}
    if cik is None:
        status = "missing_cik"
    elif not items:
        status = "no_filing"
    elif "" in raw:
        status = "missing_sic"
    elif any(not re.fullmatch("[0-9]{3,4}",s) for s in raw) or valid - table.keys():
        status = "invalid_sic"
    elif len(valid) != 1:
        status = "conflicting_sic"
    else:
        code, = valid
        status = "matched"
        result.update(sic=code,sector=table[code],filed=max(day for day,code in items))
    result["status"] = status
    return result


def classify(listings, filings, table):
    eligible = Counter(c for c,k in listings.values() if c and k in INCLUDED)
    unknown = Counter(c for c,k in listings.values() if c and k=="unknown")
    by_issuer = {c:resolve(c,filings,table) for c in {None}|eligible.keys()|unknown.keys()}
    by_listing, issuer_only = {}, {}
    for key, (cik,kind) in listings.items():
        if kind in INCLUDED:
            by_listing[key] = dict(by_issuer[cik],issuer_id=cik,kind=kind,
                                   issuer_listings=eligible[cik],source="us_directory")
    for cik, count in unknown.items():
        if by_issuer[cik]["status"] == "matched":
            issuer_only[cik,] = dict(by_issuer[cik],issuer_id=cik,kind="unknown",
                                     issuer_listings=count,status="issuer_only")
    return by_listing, issuer_only


def test_classification(table):
    a, b, c, d = ["sec:cik:" + str(k).zfill(10) for k in range(1,5)]
    dates = ("2026-07-01","2026-08-31","2026-09-30")
    checks = 0
    for raw, status in (
        (("3571","2834"),"conflicting_sic"),
        (("3571","","9999"),"missing_sic"),
        (("","3571","2834"),"missing_sic"),
        (("3571","2834","9999"),"invalid_sic"),
        (("3571","3571","3571"),"matched"),
        (("0100","100"),"matched")):
        rows = list(zip(dates,raw))
        result = resolve(a,{a:rows},table)
        assert result == resolve(a,{a:rows[::-1]},table)
        assert result["status"] == status and result["issuer_filings"] == len(rows)
        if status == "matched":
            assert result["filed"] == dates[len(rows)-1] and result["sic"] == raw[0].zfill(4)
        else:
            assert all(result[k] is None for k in ("sic","sector","filed"))
        checks += 1
    for bad in ("1","01","00100","+100"," 100","１０0","9999","0000","NaN","10.0"):
        assert resolve(a,{a:[(dates[0],bad)]},table)["status"] == "invalid_sic"
        checks += 1
    # Two venues use the same symbol for different CIKs. An unknown issue,
    # fund, warrant and preferred share cannot increase company-line counts.
    listings = {("X","A"):(a,"common"),("Y","A"):(b,"adr"),("X","B"):(a,"reit"),
                ("X","C"):(a,"fund"),("X","D"):(a,"other"),("X","E"):(a,"preferred"),
                ("X","F"):(a,"unknown"),("Y","G"):(c,"unknown"),("Y","H"):(c,"unknown"),
                ("X","I"):(None,"common"),("Y","I"):(d,"common"),("Y","J"):(b,"unknown")}
    grouped = {a:[(dates[0],"100")],b:[(dates[0],"2834"),(dates[1],"3571")],
               c:[(dates[1],"6770")]}
    observed,other = classify(listings,grouped,table)
    assert len(observed) == 5 and set(other) == {(a,),(c,)}
    assert observed["X","A"]["issuer_listings"] == 2 and observed["X","A"]["sic"] == "0100"
    assert observed["Y","A"]["status"] == "conflicting_sic"
    assert observed["X","I"]["status"] == "missing_cik" and observed["X","I"]["issuer_listings"] == 0
    assert observed["Y","I"]["status"] == "no_filing"
    assert other[a,]["issuer_listings"] == 1 and other[c,]["issuer_listings"] == 2
    assert other[c,]["sector"] == "Blank check" and other[c,]["status"] == "issuer_only"
    assert all(r["kind"] == "unknown" for r in other.values())
    return checks


def expect_invalid(call):
    try:
        call()
    except ValueError:
        return 1
    raise AssertionError("defective extract accepted")


def test_inputs():
    seed = dict(adsh="0000000001-26-000001",cik="123",sic="3571",filed="20260701",
                form="10-Q",period="20260630",fy="2026",fp="Q2",fye="1231")
    end = dict(seed,adsh="0000000001-26-000002",cik="0000000123",filed="20260930")
    assert collect([seed,end]) == {"sec:cik:0000000123":[("2026-07-01","3571"),("2026-09-30","3571")]}
    cases = 0
    for field,values in (
        ("filed",["20260630","20261001","20260931","2026-07-01","2026071","","2026W303"]),
        ("cik",["","0","0000000000","00000000123","-1","123.0","１２３"," 123","abc123"]),
        ("adsh",["",seed["adsh"],"0000000001-26-00001"])):
        for value in values:
            cases += expect_invalid(lambda:collect([seed,dict(end,**{field:value})]))
    for bad in ([],["3571","3571"],["123"],["３５７１"],[3571]):
        cases += expect_invalid(lambda:valid_codes(bad))
    return cases


def unique_object(items):
    out = dict(items)
    if len(out) != len(items):
        raise ValueError("duplicate JSON field")
    return out


def compare(path, expected, key_fields):
    found = set()
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            row = json.loads(line,object_pairs_hook=unique_object)
            key = tuple(row[k] for k in key_fields)
            if key in found or key not in expected:
                raise ValueError("duplicate or non-eligible output")
            found.add(key)
            assert set(row) == set(expected[key]).union(key_fields), "unexpected output columns"
            for field, value in expected[key].items():
                assert field in row and type(row[field]) is type(value) and row[field] == value, (key,field)
    assert found == set(expected), "missing held or linked records"
    return len(found)


def reconstruct():
    checked_text(SECTOR / "Scope.md", SCOPE_PIN)
    codes = valid_codes(json.loads(checked_text(SECTOR / "codes.json", SIC_PIN)))
    assert len(codes) == 444
    table = industries(codes)
    controls = test_inputs(), test_classification(table)
    assert controls == (24,16)
    listings = read_us()
    allowed = {cik for cik, k in listings.values() if cik and (k in INCLUDED or k=="unknown")}
    assert len(allowed) == 5821
    rows = csv.DictReader(io.StringIO(checked_text(SECTOR / "sub.csv", SUB_PIN)))
    assert tuple(rows.fieldnames) == SEC_HEADERS
    data = list(rows)
    filings = collect(data)
    assert set(filings) <= allowed, "filings outside audit subset"
    prefix_diff = sum(int(row["adsh"][:10]) != int(row["cik"]) for row in data)
    earlier_period = sum(date.fromisoformat(row["period"]) < date(2026,7,1) for row in data)
    issues, other = classify(listings,filings,table)
    assert len(issues) == 3359
    statuses = Counter(r["status"] for r in issues.values())
    assert statuses["missing_cik"] == 129
    linked = {r["issuer_id"] for r in issues.values() if r["status"]=="matched"}
    unknown_linked = {c for c, in other}
    assert {c for c in filings if resolve(c,filings,table)["status"]=="matched"} == linked | unknown_linked
    proof = dict(filings=sum(map(len,filings.values())),filers=len(filings),
                 rows=len(issues),issuer_only=len(other),status=dict(sorted(statuses.items())),
                 matched_issuers=len(linked),overlap=len(linked & unknown_linked),
                 distinct_issuers=len(linked | unknown_linked),
                 accession_prefix_diff=prefix_diff,earlier_period=earlier_period,
                 invalid_inputs=controls[0],sic_cases=controls[1])
    return issues, other, proof


def run():
    issues, other, proof = reconstruct()
    compare(SECTOR / "rows.jsonl", issues, ("venue","symbol"))
    compare(SECTOR / "filings.jsonl", other, ("issuer_id",))
    checked_text(SECTOR / "rows.jsonl","039f683aec9311e03a74515bce549284954f4ae6cc95efe0fed29c55ba4b8ee6")
    checked_text(SECTOR / "filings.jsonl","ad81f2e8ca46fbedc4ca993ce7abde9adf196efca6f73e7e5854e9f42b279365")
    return proof


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True))
