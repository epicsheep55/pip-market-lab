"""Bounded HTTPS input stage. One declared GET per source, no redirects or retries."""
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
import re
import json
from time import monotonic
from urllib.parse import urlsplit

NASDAQ = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
SEC = "https://www.sec.gov/files/company_tickers_exchange.json"
FTD = "https://www.sec.gov/files/data/fails-deliver-data/cnsfails202611b.zip"
APPROVED = {NASDAQ:2_000_000, SEC:3_000_000, FTD:3_000_000}
AGENT = "Pip-Research/1.0 (automated public securities directory study, private noncommercial use)"


def utc():
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00","Z")


def fetch(url):
    if url not in APPROVED:
        raise ValueError("url")
    origin = urlsplit(url)
    cap = APPROVED[url]
    started = monotonic()
    conn = HTTPSConnection(origin.netloc,443,timeout=12)
    meta = dict(url=url, started_utc=utc(), http=None, outcome="network_error")
    data = None
    try:
        conn.request("GET",origin.path,headers={"User-Agent":AGENT,"Accept-Encoding":"identity",
                                                  "Connection":"close","Accept":"*/*"})
        with conn.getresponse() as r:
            meta["http"] = r.status
            if r.status != 200:
                meta["outcome"] = "redirect_refused" if 300 <= r.status < 400 else "http_error"
            elif r.getheader("Content-Encoding","identity").lower() != "identity":
                meta["outcome"] = "encoding"
            else:
                parts = bytearray()
                while len(parts) <= cap and monotonic()-started < 18:
                    b = r.read(min(65536,cap-len(parts)+1))
                    if not b:
                        break
                    parts.extend(b)
                n = r.getheader("Content-Length")
                if (len(parts) > cap or monotonic()-started >= 18 or not parts
                        or n is not None and (not re.fullmatch(r"[0-9]{1,10}",n) or int(n)!=len(parts))):
                    meta["outcome"] = "length_or_deadline"
                else:
                    meta["bytes"] = len(parts)
                    meta["sha256"] = sha256(parts).hexdigest()
                    prefix = {NASDAQ:b"Symbol|Security Name|", SEC:b"{", FTD:b"PK\x03\x04"}[url]
                    if bytes(parts[:128]).lstrip(b" \t\r\n\xef\xbb\xbf").startswith(prefix):
                        data = bytes(parts)
                        meta["outcome"] = "received"
                    else:
                        meta["outcome"] = "unexpected_body"
    except (HTTPException, OSError, ValueError):
        meta["outcome"] = "network_error"
    finally:
        conn.close()
    meta["retrieved_utc"] = utc()
    return meta, data


def save(path, data):
    with path.open("xb") as out:
        out.write(data)


def manifest(path, info):
    save(path,(json.dumps(info,sort_keys=True,indent=2)+"\n").encode("ascii"))


def directories(dest):
    dest = Path(dest)
    if not dest.is_dir() or any(dest.iterdir()):
        raise ValueError("require_empty_destination")
    inputs = dest/"inputs"
    inputs.mkdir()
    for key,url,name in (("nasdaq",NASDAQ,"nasdaq.txt"),("sec",SEC,"sec.json")):
        meta,body = fetch(url)
        manifest(inputs/(key+".receipt.json"),meta)
        if body is not None:
            save(inputs/name,body)
