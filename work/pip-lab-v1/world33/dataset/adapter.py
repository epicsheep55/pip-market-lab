"""Nasdaq Listed and SEC exchange associations. No IO on import, one GET per input on collect."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE = Path(__file__).resolve().parent
SOURCE = "us_directory"
SEC_VENUES = ("NYSE","CBOE","TXSE")
HEADER = "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares"
TERMS = [
    "https://www.nasdaqtrader.com/Trader.aspx?id=symbollookup",
    "https://www.nasdaqtrader.com/trader.aspx?id=symboldirdefs",
    "https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
    "https://www.sec.gov/about/privacy-information",
]


def digest(data):
    return sha256(data).hexdigest()


def encoded(rows):
    return "".join(json.dumps(r,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n"
                   for r in rows).encode("ascii")


def document(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")


def need(ok):
    if not ok:
        raise ValueError("directory_contract")


def text_ok(value, limit):
    return type(value) is str and len(value) <= limit and value.isprintable() and bool(value.strip())


def words(name):
    # Compare entire issuer labels. Never edit the original ticker.
    table = {"INCORPORATED":"INC","CORPORATION":"CORP","LIMITED":"LTD",
             "COMPANY":"CO","AND":"&","HOLDINGS":"HLDGS","HOLDING":"HLDG",
             "INTERNATIONAL":"INTL","TECHNOLOGIES":"TECHS"}
    parts = re.findall(r"[A-Z0-9]+|&",name.upper().replace("'","").replace("\u2019",""))
    return tuple(table.get(s,s) for s in parts)


def issuer_matches(name, other):
    one = words(name.split(" - ",1)[0])
    two = words(re.sub(r"\s*/[A-Z]{2}/?$","",other))
    return one == two and len("".join(one)) >= 4


def nasdaq(raw):
    lines = raw.decode("utf-8-sig").splitlines()
    need(len(lines)>=3 and lines[0] == HEADER)
    tail = re.fullmatch(r"File Creation Time:\s*(\d{10}:\d{2})\|{7}",lines[-1])
    need(tail)
    stamp = datetime.strptime(tail[1],"%m%d%Y%H:%M").isoformat(timespec="minutes")
    rows = []
    for i,line in enumerate(lines[1:-1],2):
        s,n,cat,test,status,lot,etf,nextshares = line.split("|")
        need(re.fullmatch(r"[A-Z0-9]{1,8}(?:\.[A-Z0-9]{1,4})?",s) and text_ok(n,512)
             and cat in ("S","G","Q") and test in ("Y","N")
             and etf in ("Y","N") and nextshares in ("Y","N")
             and re.fullmatch(r"[A-Z]",status) and re.fullmatch(r"[1-9]\d{0,5}",lot))
        rows.append((i,s,n,cat,test,status,int(lot),etf,nextshares))
    return rows, stamp


def unique(pairs):
    d = dict(pairs)
    need(len(d)==len(pairs))
    return d


def sec(raw):
    data = json.loads(raw,object_pairs_hook=unique)
    need(type(data) is dict and data.keys()=={"fields","data"}
         and data["fields"]==["cik","name","ticker","exchange"]
         and type(data["data"]) is list and data["data"])
    output = []
    for i,record in enumerate(data["data"],1):
        need(type(record) is list and len(record)==4)
        cik,name,symbol,venue = record
        need(type(cik) is int and 0<cik<10**10 and text_ok(name,512)
             and (symbol is None or text_ok(symbol,32)) and (venue is None or text_ok(venue,32)))
        output.append((i,"sec:cik:%010d"%cik,name,symbol,venue))
    return output


def row(provider,line,venue,symbol,name,kind,subtype,cik,sec_line,**fields):
    return dict(source=SOURCE,provider=provider,line=line,sec_line=sec_line,
                country="US",venue=venue,symbol=symbol,name=name,kind=kind,
                subtype=subtype,isin=None,issuer_id=cik,sector=None,asof=None,
                currency=None,price=None,price_kind="none",prior=None,prior_asof=None,
                volume=None,**fields)


def merge(nas, associations, classify, have_nasdaq):
    excluded, rows = [], []
    active = Counter(t[1] for t in nas if t[4]=="N")
    duplicates = Counter((e,s) for _,_,_,s,e in associations)
    lookup = {s:(i,c,n) for i,c,n,s,e in associations if e=="Nasdaq" and duplicates[e,s]==1}
    def omit(provider,i,s,why):
        excluded.append(dict(provider=provider,line=i,symbol=s,reason=why))
    linked = set()
    for i,s,n,cat,test,status,lot,etf,nextshares in nas:
        if test=="Y" or active[s]!=1:
            omit("nasdaq",i,s,"test" if test=="Y" else "ambiguous_symbol")
            continue
        kind,subtype = classify(n,etf)
        if nextshares=="Y":
            kind,subtype="other","nextshares"
        c = j = None
        if s in lookup and issuer_matches(n,lookup[s][2]):
            j,c,_ = lookup[s]
            linked.add(j)
        rows.append(row("nasdaq",i,"XNAS",s,n,kind,subtype,c,j,
                     etf_flag=etf,market_category=cat,financial_status=status,
                     nextshares=nextshares,round_lot=lot))
    for i,c,n,s,e in associations:
        if e not in (*SEC_VENUES,"Nasdaq"):
            omit("sec",i,s,"otc" if e=="OTC" else "unspecified_or_other_exchange")
        elif not s or not re.fullmatch("[A-Z0-9][A-Z0-9.-]{0,13}",s):
            omit("sec",i,s,"unsupported_symbol")
        elif duplicates[e,s]!=1:
            omit("sec",i,s,"ambiguous_association")
        elif e=="Nasdaq" and have_nasdaq:
            if i not in linked:
                omit("sec",i,s,"issuer_not_verified" if s in active else "absent_exchange_record")
        else:
            rows.append(row("sec",i,"XNAS" if e=="Nasdaq" else e,s,n,"unknown","issuer_only",
                            c,i,etf_flag=None,market_category=None,financial_status=None,
                            nextshares=None,round_lot=None))
    rows.sort(key=lambda r:(r["venue"],r["symbol"]))
    need(len(rows)==len({(r["venue"],r["symbol"]) for r in rows}))
    need(len(rows)+len(excluded)+len(linked)==len(nas)+len(associations))
    return rows,excluded,len(linked)


def rebuild(dest):
    net = run_path(str(HERE/"fetch.py"))
    classify = run_path(str(HERE/"coverage/kind.py"))["classify"]
    inputs = Path(dest)/"inputs"
    nas, assoc, stamp, hashes, components = [], [], None, {}, {}
    for key,file,url,parser in (("nasdaq","nasdaq.txt",net["NASDAQ"],nasdaq),
                                 ("sec","sec.json",net["SEC"],sec)):
        receipt = key+".receipt.json"
        receipt_bytes = (inputs/receipt).read_bytes()
        meta = json.loads(receipt_bytes,object_pairs_hook=unique)
        hashes["inputs/"+receipt] = digest(receipt_bytes)
        need(meta["url"]==url)
        components[key] = meta
        if meta["outcome"]!="received":
            need(not (inputs/file).exists())
            continue
        raw = (inputs/file).read_bytes()
        need(meta["http"]==200 and meta["bytes"]==len(raw) and meta["sha256"]==digest(raw))
        hashes["inputs/"+file] = digest(raw)
        try:
            parsed = parser(raw)
        except (ValueError,TypeError,KeyError):
            meta["outcome"]="invalid_payload"
            continue
        if key=="nasdaq":
            nas,stamp = parsed
        else:
            assoc = parsed
    rows,omitted,links = merge(nas,assoc,classify,stamp is not None)
    blobs = {"rows.jsonl":encoded(rows),"dispositions.jsonl":encoded(omitted)}
    hashes.update({k:digest(v) for k,v in blobs.items()})
    status = "ok" if nas and assoc and rows else "partial" if rows else "unavailable"
    summary = dict(source=SOURCE,sources=[x["url"] for x in components.values()],
        retrieved_utc=max(c["retrieved_utc"] for c in components.values()),asof=None,
        status=status,rows=len(rows),scope="Nasdaq Listed non-test issues and US SEC major exchange ticker associations",
        units="Directory only. No currency, price, volume, return or trading date.",
        limitations=[
            "Coverage outside Nasdaq reflects SEC search associations, not exchange-certified active issues.",
            "SEC NYSE, CBOE and TXSE labels are preserved without inferring a more specific listing segment.",
            "One issuer can have multiple symbols. An SEC CIK is an issuer association, not a security identifier.",
            "SEC-only names do not identify instrument type. Nasdaq kinds reflect descriptor rules and explicit ETF flags.",
            "Nasdaq file creation is not a trade date. The SEC file supplies no effective date.",
            "OTC, uncertain venues and conflicts are counted separately in dispositions.jsonl.",
        ],terms="Nasdaq Listed exemption in Symbol Lookup. SEC public information with attribution. Private analysis only.",
        terms_urls=TERMS,hashes=hashes,components=components,
        nasdaq_created_local=stamp,nasdaq_records=len(nas),sec_records=len(assoc),
        issuer_links=links,excluded=dict(Counter(r["reason"] for r in omitted)),
        counts={k:dict(Counter(r[k] for r in rows)) for k in ("provider","venue","kind","subtype")})
    return dict(blobs,**{"source.json":document(summary)})


def finish(dest):
    net = run_path(str(HERE/"fetch.py"))
    blobs = rebuild(dest)
    for name,value in blobs.items():
        net["save"](Path(dest)/name,value)
    return json.loads(blobs["source.json"])


def collect(destination):
    """One authorized collection to a pre-created, empty destination."""
    run_path(str(HERE/"fetch.py"))["directories"](destination)
    return finish(destination)
