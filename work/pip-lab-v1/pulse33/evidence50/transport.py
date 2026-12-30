"""Bounded public document reader. A caller must explicitly request one allowlisted path."""
from datetime import UTC,datetime
from hashlib import sha256
from http.client import HTTPSConnection,HTTPException
import re
from time import monotonic
from urllib.parse import urlsplit

HALTS="https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
FED="https://www.federalreserve.gov/feeds/press_monetary.xml"
BOI="https://www.boi.org.il/en/"
LIMIT=2_000_000


def now():
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00","Z")


def fetch(url,permitted,*,html=False):
    if url not in permitted:
        raise ValueError("unapproved source")
    q=urlsplit(url)
    if (q.scheme!="https" or q.netloc not in {"www.boi.org.il","www.nasdaqtrader.com","www.federalreserve.gov"}
            or q.fragment or html and q.netloc!="www.boi.org.il"
            or q.netloc!="www.boi.org.il" and url not in (HALTS,FED)
            or any(ord(c)<33 or ord(c)>126 for c in url)):
        raise ValueError("invalid public document address")
    result=dict(requested_utc=now(),url=url,status="unavailable",http=None,type=None,bytes=None,
                seen_utc=None,sha256=None,transport_reason=None,requests=1,raw_retained=False)
    started=monotonic()
    conn=HTTPSConnection(q.netloc,timeout=18)
    raw=None
    try:
        conn.request("GET",q.path+("?"+q.query if q.query else ""),
                     headers={"User-Agent":"PublicRSSReader/1.0 (one-time research)",
                              "Accept":"text/html" if html else "application/rss+xml,application/xml,text/xml,application/atom+xml",
                              "Accept-Encoding":"identity","Connection":"close"})
        response=conn.getresponse()
        result["http"]=response.status
        media=response.getheader("Content-Type","").split(";")[0].strip().lower()
        result["type"]=media if re.fullmatch(r"[a-z0-9.+/-]{1,64}",media) else None
        if response.status!=200:
            result["transport_reason"]="http_status"
        elif media not in ({"text/html","application/xhtml+xml"} if html else
                           {"text/xml","application/xml","application/rss+xml","application/atom+xml"}):
            result["transport_reason"]="unexpected_type"
        elif response.getheader("Content-Encoding","identity").casefold()!="identity":
            result["transport_reason"]="unexpected_encoding"
        elif response.length is not None and response.length>LIMIT:
            result["transport_reason"]="over_size"
        else:
            length=response.length
            data=bytearray()
            while len(data)<=LIMIT and monotonic()-started<25:
                piece=response.read1(min(65536,LIMIT+1-len(data)))
                if not piece:
                    break
                data.extend(piece)
            if monotonic()-started>=25 or len(data)>LIMIT or not data or length is not None and len(data)!=length:
                result["transport_reason"]="incomplete_or_bound"
            else:
                raw=bytes(data)
                result.update(status="received",sha256=sha256(raw).hexdigest(),bytes=len(raw))
    except (OSError,HTTPException,ValueError):
        result["transport_reason"]="read_error"
    finally:
        result["seen_utc"]=now()
        conn.close()
    return result,raw
