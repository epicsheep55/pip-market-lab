"""Read the approved public BOI directory once. Store only RSS link metadata."""
from html.parser import HTMLParser
from pathlib import Path
import json,re,runpy
from urllib.parse import urljoin,urlsplit

HERE=Path(__file__).resolve().parent
T=runpy.run_path(str(HERE/"transport.py"))
HOME=T["BOI"]


class Directory(HTMLParser):
    def __init__(self,base):
        super().__init__()
        self.base=base
        self.links=[]
        self.active=None

    def handle_starttag(self,tag,attrs):
        if tag not in ("a","link"):
            return
        attr=dict(attrs)
        link=urljoin(self.base,attr.get("href") or "")
        p=urlsplit(link)
        if p.scheme!="https" or p.netloc!="www.boi.org.il" or p.fragment or len(link)>280:
            return
        if not link.isascii() or not re.fullmatch(r"[A-Za-z0-9/.%?=_&:~+-]+",link):
            return
        kind="".join([attr.get("type") or "",attr.get("title") or "",attr.get("aria-label") or ""])
        if re.search(r"(rss|atom|feed|\.xml)",link+" "+kind,re.I):
            self.links.append(link)
        if tag=="a":
            self.active=link

    def handle_endtag(self,tag):
        if tag=="a":
            self.active=None

    def handle_data(self,data):
        if self.active and re.search(r"\bRSS\b|\bAtom\b",data,re.I):
            self.links.append(self.active)


def inspect(url,output):
    directory=HERE/"discovery"
    directory.mkdir(exist_ok=True)
    if url!=HOME:
        home=json.loads((directory/"home.json").read_bytes())
        if url not in home["official_rss_links"] or home["status"]!="received":
            raise ValueError("missing directory link")
    with (directory/output).open("x",encoding="utf8",newline="\n") as f:
        result,body=T["fetch"](url,[url],html=True)
        result["official_rss_links"]=[]
        if body:
            doc=Directory(url)
            doc.feed(body.decode("utf8","replace"))
            result["official_rss_links"]=sorted(set(doc.links))[:36]
        json.dump(result,f,sort_keys=True,indent=2)
    return result
