"""PIP-534. Offline SEC industry labels, separate issuer and listing populations."""
import csv
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
DIRECTORY = HERE.parent / "dataset/first/rows.jsonl"
PINS = {
    "sub.csv":"fadeff141e635208e13de3357bfb8549b91ebd5df1b7204268f30d7bfac89580",
    "lines.csv":"339e915075a58fad9fe317406f3e3d1c3062a3ee445e3a0ca0ffcc8d7f007d94",
    "facts.csv":"da35c6fdb2089df981c1aeec78d62426dd1e9b20942d6a3c12a2bbb4c29020c3",
    "Archive.json":"0a307a9125ae4d02050cf7b57cbe231848510e2a1f02b4c7b9aec82aee434ed0",
    "codes.json":"2935ae533fbe6ddd54ece6e258e01b2122a91b21e2c077a4321fcdd97517338e"
}
ROW_PIN = "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2"
KINDS = {"common", "adr", "reit"}
SPECIAL = {"6770":"Blank check", "8880":"Depositary receipts", "8888":"Foreign government",
           "9721":"International affairs", "9995":"Non-operating"}
RANGES = ((1,9,"Agriculture, forestry and fishing"), (10,14,"Mining"), (15,17,"Construction"),
          (20,39,"Manufacturing"), (40,49,"Transport, communications and utilities"),
          (50,51,"Wholesale trade"), (52,59,"Retail trade"),
          (60,67,"Finance, insurance and real estate"), (70,89,"Services"))


def bucket(sic):
    if sic in SPECIAL:
        return SPECIAL[sic]
    return next(label for lower, upper, label in RANGES if lower <= int(sic[:2]) <= upper)


def read_csv(name):
    with (HERE/name).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def pin(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",",":"), sort_keys=True)+"\n"


def load():
    assert pin(DIRECTORY)==ROW_PIN and all(pin(HERE/name)==sha for name,sha in PINS.items())
    directory = list(map(json.loads, DIRECTORY.read_bytes().splitlines()))
    assert len(directory) == len(set((r["venue"],r["symbol"]) for r in directory)) == 8852
    for item in directory:
        issuer = item["issuer_id"]
        assert not issuer or (re.fullmatch(r"sec:cik:[0-9]{10}",issuer) and int(issuer[8:])>0)
    supported = {r["issuer_id"] for r in directory if r["kind"] in KINDS|{"unknown"}}
    codes = set(json.loads((HERE/"codes.json").read_bytes()))
    assert len(codes)==444 and all(bucket(x) for x in codes)
    by_issuer = defaultdict(list)
    ids = set()
    for row in read_csv("sub.csv"):
        assert re.fullmatch("[0-9]{1,10}", row["cik"]) and int(row["cik"])>0
        key = "sec:cik:"+row["cik"].zfill(10)
        assert key in supported and row["adsh"] not in ids
        ids.add(row["adsh"])
        dt = datetime.strptime(row["filed"], "%Y%m%d")
        assert "20260701"<=row["filed"]<="20260930" and dt.strftime("%Y%m%d")==row["filed"]
        by_issuer[key].append(row)
    return directory, codes, by_issuer


def classify(issuer, cases, codes, counts):
    def status(reason, code=None):
        return dict(issuer_id=issuer, issuer_listings=counts[issuer] if issuer else 0,
                    issuer_filings=len(cases), status=reason, sic=code,
                    filed=datetime.strptime(max(r["filed"] for r in cases),"%Y%m%d").date().isoformat() if code else None,
                    sector=bucket(code) if code else None)
    if not issuer:
        return status("missing_cik")
    if not cases:
        return status("no_filing")
    raw = {r["sic"] for r in cases}
    if "" in raw:
        return status("missing_sic")
    if any(not re.fullmatch("[0-9]{3,4}",s) or s.zfill(4) not in codes for s in raw):
        return status("invalid_sic")
    normalized = {s.zfill(4) for s in raw}
    if len(normalized)!=1:
        return status("conflicting_sic")
    return status("matched",normalized.pop())


def join():
    directory, codes, by_issuer = load()
    primary = [r for r in directory if r["kind"] in KINDS]
    unknown = [r for r in directory if r["kind"]=="unknown"]
    q = Counter(r["issuer_id"] for r in primary)
    u = Counter(r["issuer_id"] for r in unknown)
    rows = []
    for d in primary:
        k = d["issuer_id"]
        result = classify(k,by_issuer.get(k,[]),codes,q)
        result.update({s:d[s] for s in ("source","venue","symbol","kind")})
        rows.append(result)
    issuer_rows = []
    unresolved = Counter()
    for k in sorted(i for i in u if i):
        result = classify(k,by_issuer.get(k,[]),codes,u)
        if result["status"]=="matched":
            issuer_rows.append(dict(result,status="issuer_only",kind="unknown"))
        else:
            unresolved[result["status"]]+=1
    attributed = [r for r in rows if r["status"]=="matched"]
    unique = {r["issuer_id"]:r for r in attributed}
    observed = [r["filed"] for case in by_issuer.values() for r in case]
    also = len(set(unique)&{r["issuer_id"] for r in issuer_rows})
    totals = dict(rows=len(rows),directory_rows=len(directory),universe_by_kind=Counter(r["kind"] for r in primary),
                  matched_rows=len(attributed),distinct_matched_issuers=len(unique),
                  listing_status=Counter(r["status"] for r in rows),matched_by_kind=Counter(r["kind"] for r in attributed),
                  sector_by_listing=Counter(r["sector"] for r in attributed),
                  sector_by_issuer=Counter(r["sector"] for r in unique.values()),
                  distinct_codes=len({r["sic"] for r in attributed}),
                  unknown_rows=len(unknown),unknown_missing_cik=u[None],unknown_issuers=sum(1 for i in u if i),
                  unknown_issuer_status=dict(issuer_only=len(issuer_rows),**unresolved),
                  unknown_rows_with_issuer_code=sum(r["issuer_listings"] for r in issuer_rows),
                  unknown_only_file_rows=len(issuer_rows),shared_issuer_ids=also,
                  distinct_combined_issuers=len(unique)+len(issuer_rows)-also,
                  matched_multiple_listing_issuers=sum(r["issuer_listings"]>1 for r in unique.values()),
                  filing_observations=len(observed),distinct_q3_issuers=len(by_issuer),
                  filed_range=[datetime.strptime(d,"%Y%m%d").date().isoformat() for d in (min(observed),max(observed))])
    return rows, issuer_rows, totals, by_issuer


def write_new(name,data):
    with (HERE/name).open("x",encoding="utf-8",newline="\n") as file:
        file.write(data)

