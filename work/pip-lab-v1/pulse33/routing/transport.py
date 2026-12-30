"""One anonymous read per approved company feed. Never follow a redirect."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
from time import monotonic
from urllib.parse import urlsplit


FEEDS = {
    "apple":"https://www.apple.com/newsroom/rss-feed.rss",
    "amd":"https://ir.amd.com/news-events/press-releases/rss",
    "nvidia":"https://nvidianews.nvidia.com/releases.xml",
    "tower":"https://towersemi.com/feed/",
    "teva":"https://ir.tevapharm.com/rss/pressrelease.aspx",
    "alphabet":"https://abc.xyz/investor/rss/pressrelease.aspx",
    "microsoft":"https://news.microsoft.com/feed/",
    "amazon":"https://press.aboutamazon.com/rss.xml",
}
LIMIT = 1_048_576
DEADLINE = 12


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(slug):
    """Return receipt and ephemeral bytes, with no caller-controlled addresses."""
    target = FEEDS[slug]
    u = urlsplit(target)
    start = monotonic()
    receipt = dict(source=slug,feed_url=target,started_utc=now(),http_status=None,
                   outcome="unavailable",bytes_read=0,body_sha256=None)
    body = b""
    connection = HTTPSConnection(u.hostname,timeout=6)
    try:
        connection.request("GET",u.path,headers={
            "User-Agent":"PipPrivateResearch/1.0 (one-time public issuer feed check)",
            "Accept":"application/rss+xml, application/atom+xml, application/xml, text/xml",
            "Accept-Encoding":"identity","Connection":"close",
        })
        with connection.getresponse() as response:
            receipt["http_status"]=response.status
            encoding=response.getheader("Content-Encoding") or "identity"
            size=response.getheader("Content-Length")
            if response.status != 200:
                receipt["outcome"] = "redirect_held" if 300<=response.status<400 else "http_unavailable"
            elif encoding.lower()!="identity":
                receipt["outcome"]="encoded_body"
            elif size is not None and (not size.isdecimal() or len(size)>9 or int(size)>LIMIT):
                receipt["outcome"]="invalid_size"
            elif "html" in (response.getheader("Content-Type") or "").lower():
                receipt["outcome"]="not_xml"
            else:
                chunks = bytearray()
                while len(chunks)<=LIMIT:
                    if monotonic()-start>DEADLINE:
                        raise TimeoutError
                    piece=response.read1(min(LIMIT+1-len(chunks),65536))
                    if not piece:
                        break
                    chunks.extend(piece)
                receipt["bytes_read"]=len(chunks)
                if not 0<len(chunks)<=LIMIT or (size is not None and int(size)!=len(chunks)):
                    receipt["outcome"]="invalid_size"
                elif monotonic()-start>DEADLINE:
                    receipt["outcome"]="timeout"
                else:
                    body=bytes(chunks)
                    receipt.update(body_sha256=sha256(body).hexdigest(),outcome="received")
    except TimeoutError:
        receipt["outcome"]="timeout"
    except (OSError,HTTPException,ValueError):
        receipt["outcome"]="transport_unavailable"
    finally:
        connection.close()
    receipt["seen_utc"]=now()
    if receipt["seen_utc"]<receipt["started_utc"]:
        receipt["outcome"]="clock_regression"
        body=b""
    return receipt,body


def read_once(sources):
    sources=tuple(sources)
    if len(sources)!=len(set(sources)) or not set(sources)<=set(FEEDS):
        raise ValueError("Unrecognized issuer selection")
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(read,sources))
