"""Bounded RSS and Atom declarations only. No navigation or article collection."""
from datetime import UTC, datetime
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
import re
from time import monotonic
from urllib.parse import urlsplit


HOSTS={"microsoft":"blogs.microsoft.com", "nvidia":"blogs.nvidia.com",
       "google":"blog.google", "amazon":"press.aboutamazon.com"}
MAX_HEAD=131072
MAX_FEED=1048576
_TYPES=("application/rss+xml","application/atom+xml")
_DENIED=("https://press.aboutamazon.com/rss.xml","https://abc.xyz/investor/rss/pressrelease.aspx")


def _address(slug,value):
    if type(value) is not str or len(value)>300 or not value.isascii():
        return None
    origin="https://"+HOSTS[slug]
    if value.startswith("/") and not value.startswith("//"):
        value=origin+value
    if not re.fullmatch(re.escape(origin)+r"/[A-Za-z0-9._~/-]+",value):
        return None
    pieces=urlsplit(value).path[1:].removesuffix("/").split("/")
    if any(not p or p in (".","..") or "comment" in p.lower() for p in pieces):
        return None
    if value.lower().rstrip("/") in _DENIED:
        return None
    return value


class _Head(HTMLParser):
    def __init__(self,slug):
        super().__init__()
        self.slug=slug
        self.open=False
        self.done=False
        self.hold=False
        self.inert=[]
        self.links=set()

    def handle_starttag(self,tag,attrs):
        if self.done:
            return
        if tag in ("template","noscript","svg","math","iframe","script","style","title"):
            self.inert.append(tag)
        if self.inert:
            return
        if tag not in ("html","head","link","meta","base"):
            self.hold=True
        if tag=="head":
            if self.open:
                self.hold=True
            self.open=True
        if not self.open:
            return
        data=dict(attrs)
        if len(data)!=len(attrs):
            self.hold=True
            return
        if tag=="base" or tag=="meta" and (data.get("http-equiv") or "").strip().lower()=="refresh":
            self.hold=True
        if tag!="link":
            return
        mime=(data.get("type") or "").lower()
        if mime not in _TYPES or (data.get("rel") or "").lower()!="alternate":
            return
        if "disabled" in data:
            self.hold=True
            return
        url=_address(self.slug,data.get("href"))
        if url:
            self.links.add((url,mime))

    def handle_endtag(self,tag):
        if self.inert:
            if tag==self.inert[-1]:
                self.inert.pop()
            elif tag in ("template","noscript","svg","math","iframe","script","style","title"):
                self.hold=True
            return
        if tag=="head" and self.open:
            self.done=True

    def handle_data(self,text):
        if not self.done and not self.inert and text.strip():
            self.hold=True


def discover(slug,html_bytes):
    if type(slug) is not str or slug not in HOSTS or type(html_bytes) is not bytes or not 0<len(html_bytes)<=MAX_HEAD:
        return None
    try:
        parser=_Head(slug)
        parser.feed(html_bytes.decode("utf-8-sig"))
        parser.close()
        if parser.open and parser.done and not parser.hold and len(parser.links)==1:
            return next(iter(parser.links))[0]
    except (UnicodeError,ValueError,RecursionError,AssertionError):
        pass
    return None


def _utc():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get(slug,feed=None):
    host=HOSTS[slug]
    if feed is not None and (_address(slug,feed)!=feed or not feed.startswith("https://")):
        raise ValueError("unregistered address")
    root=feed is None
    url=feed or ("https://"+host+"/")
    limit=MAX_HEAD if root else MAX_FEED
    record=dict(source=slug,url=url,http_status=None,outcome="unavailable",started_utc=_utc(),
                body_sha256=None,bytes_read=0)
    client=HTTPSConnection(host,timeout=6)
    started=monotonic()
    body=b""
    try:
        client.request("GET",urlsplit(url).path,headers={
            "User-Agent":"PipPrivateResearch/1.0 (one-time public feed discovery)",
            "Accept":"text/html" if root else "application/rss+xml, application/atom+xml, application/xml, text/xml",
            "Accept-Encoding":"identity","Connection":"close"})
        with client.getresponse() as response:
            record["http_status"]=response.status
            if response.status!=200:
                record["outcome"]="redirect_held" if 300<=response.status<400 else "http_unavailable"
            elif (response.getheader("Content-Encoding") or "identity").lower()!="identity":
                record["outcome"]="encoded_body"
            elif (("html" in (response.getheader("Content-Type") or "").lower())!=root):
                record["outcome"]="wrong_type"
            else:
                buf=bytearray()
                size=response.getheader("Content-Length")
                while len(buf)<=limit:
                    if monotonic()-started>12:
                        raise TimeoutError
                    part=response.read1(min(limit+1-len(buf),8192 if root else 65536))
                    if not part:
                        break
                    buf.extend(part)
                    if root:
                        end=re.search(rb"</head\s*>",buf,re.I)
                        if end:
                            del buf[end.end():]
                            break
                record["bytes_read"]=len(buf)
                if monotonic()-started>12:
                    raise TimeoutError
                if not 0<len(buf)<=limit or (not root and size is not None and str(len(buf))!=size):
                    record["outcome"]="invalid_size"
                else:
                    body=bytes(buf)
                    record.update(outcome="received",body_sha256=sha256(body).hexdigest())
    except TimeoutError:
        record["outcome"]="timeout"
    except (OSError,HTTPException,ValueError):
        record["outcome"]="transport_unavailable"
    finally:
        client.close()
    record["seen_utc"]=_utc()
    if record["started_utc"]>record["seen_utc"]:
        record["outcome"]="clock_regression"
        body=b""
    return record,body


def _declaration(slug):
    record,head=_get(slug)
    return record | dict(declared_url=discover(slug,head))


def declared_sources():
    """One metadata pass only. Never read a feed from a rejected declaration."""
    return [_declaration(slug) for slug in HOSTS]
