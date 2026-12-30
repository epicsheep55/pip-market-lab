"""Bounded direct issuer reads during the single authorized news review only."""
from pathlib import Path
from urllib.parse import urlsplit,urljoin
from datetime import UTC,datetime
from http.client import HTTPSConnection
from html.parser import HTMLParser
from hashlib import sha256
import json,re,sys,concurrent.futures

ROOT=Path(__file__).resolve().parent
HOSTS={
    "NVDA":{"nvidianews.nvidia.com","investor.nvidia.com"},
    "AMD":{"ir.amd.com","www.amd.com"},
    "MSFT":{"www.microsoft.com","news.microsoft.com"},
    "GOOGL":{"abc.xyz","www.abc.xyz","s206.q4cdn.com","blog.google"},
}
START={
    "NVDA":"https://nvidianews.nvidia.com/news",
    "AMD":"https://ir.amd.com/news-events/press-releases",
    "MSFT":"https://news.microsoft.com/source/press-releases/",
    "GOOGL":"https://abc.xyz/investor/",
}


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
        self.words=[]
        self.dates=[]
        self.inert=0
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag in {"script","style","noscript","svg"}:
            self.inert+=1
        if self.inert:
            return
        if tag=="a" and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag=="time":
            self.dates.append(str(attrs.get("datetime",""))[:40])
        if tag=="meta" and any(s in (attrs.get("property") or attrs.get("name") or "").lower()
                               for s in ("publish","article:modified","date")):
            self.dates.append(str(attrs.get("content",""))[:60])
    def handle_endtag(self,tag):
        if tag in {"script","style","noscript","svg"}:
            self.inert=max(self.inert-1,0)
    def handle_data(self,s):
        if self.inert:
            return
        s=" ".join(s.split())
        if s and not re.search(r"@|(?:\d[- ()]*){10,}",s):
            self.words.append(s)


def get(symbol,url):
    rec=dict(symbol=symbol,url=url,started_utc=now(),status="network_error",http=None)
    blob=None
    parts=urlsplit(url)
    if parts.scheme!="https" or parts.netloc not in HOSTS[symbol] or parts.query or parts.fragment:
        raise ValueError("issuer_scope")
    c=HTTPSConnection(parts.netloc,443,timeout=10)
    try:
        c.request("GET",parts.path or "/",headers={"User-Agent":"Pip-Research/1.0 (public issuer disclosure review, private noncommercial use)",
                  "Accept":"text/html,application/pdf,application/xml","Accept-Encoding":"identity","Connection":"close"})
        with c.getresponse() as r:
            rec["http"]=r.status
            if r.status in (301,302,303,307,308):
                rec["status"]="redirect"
                target=urljoin(url,r.getheader("Location",""))
                v=urlsplit(target)
                if v.scheme=="https" and v.netloc in HOSTS[symbol] and not v.query and not v.fragment:
                    rec["issuer_redirect"]=target
            elif r.status!=200:
                rec["status"]="access_gap"
            elif r.getheader("Content-Encoding","identity")!="identity":
                rec["status"]="encoding"
            else:
                data=r.read(3_000_001)
                if 0<len(data)<=3_000_000:
                    rec.update(status="received",bytes=len(data),sha256=sha256(data).hexdigest())
                    blob=data
                else:
                    rec["status"]="size"
    except Exception:
        pass
    finally:
        c.close()
    rec["retrieved_utc"]=now()
    return rec,blob


def read(symbol,url,tag,links=None,words=None,raw=None,limit=22):
    path=ROOT/"log"/(tag+".json")
    path.parent.mkdir(exist_ok=True)
    if path.exists() or not re.fullmatch("[a-z0-9_-]+",tag):
        raise ValueError("already_read")
    rec,data=get(symbol,url)
    with path.open("xb") as f:
        f.write((json.dumps(rec,sort_keys=True,indent=2)+"\n").encode())
    out=[tag,rec["status"],rec["http"],rec.get("issuer_redirect"),rec.get("bytes")]
    if data and not data.startswith(b"%PDF"):
        doc=Document()
        text=data.decode("utf-8",errors="replace")
        doc.feed(text)
        out.extend([doc.dates[:4],len(doc.links)])
        if links:
            items=list(dict.fromkeys(l for l in doc.links if re.search(links,l,re.I) and "@ " not in l))
            out.append(items[:limit])
        if words:
            items=[s[:300] for s in doc.words if re.search(words,s,re.I) and "@" not in s]
            out.append(items[:limit])
        if raw:
            out.append([m[0][:240] for m in list(re.finditer(raw,text,re.I))[:limit]])
    return out
