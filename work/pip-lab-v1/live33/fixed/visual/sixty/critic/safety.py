"""Parse an anonymous local report as inert text. Never run page code."""
from html.parser import HTMLParser
import re

TAGS=set(("html head meta title style body header footer nav main section article aside div span time "
          "h1 h2 h3 h4 p strong em i b small mark dl dt dd ol ul li br hr table caption thead tbody tr td th a").split())
OPAQUE=re.compile(r"https?:|javascript:|file:|data:|[1-9A-HJ-NP-Za-km-z]{32,}|[0-9a-f]{40,}|"
                  r"(?:secret|token|api[_-]?key|password)\s*[:=]|[\u200b-\u200f\u202a-\u202e\u2066-\u2069]",re.I)


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def plain(words):
    return " ".join(" ".join(words).lower().split())


class Page(HTMLParser):
    def __init__(self,source):
        super().__init__()
        self.stack=[]
        self.links={}
        self.labels=[]
        self.words=[]
        self.ids={}
        self.csp=0
        self.feed(source)
        self.close()
        need(self.csp==1 and not self.stack and self.words,"incomplete document")
        need(all(i in self.ids and plain(self.ids[i]) for i in self.labels),"missing label")
        self.text=plain(self.words)
        self.named={k:plain(v) for k,v in self.ids.items()}
        self.links={k:plain(v) for k,v in self.links.items()}
        need(all(self.links.values()) and self.links,"unlabeled links")

    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        need(tag in TAGS and len(d)==len(attrs),"active element or duplicate attribute")
        if tag=="meta":
            need(set(d)<={"content","http-equiv","name","charset"},"active metadata")
            if "http-equiv" in d:
                policy=d.get("content","")
                need(d["http-equiv"].lower()=="content-security-policy" and
                     all(p in policy for p in ("default-src 'none'","base-uri 'none'","form-action 'none'")),"unsafe policy")
                self.csp+=1
            return
        for k,v in d.items():
            need(v is not None and not OPAQUE.search(v),"opaque or active value")
        if tag=="a":
            href=d.pop("href",None)
            need(href and re.fullmatch(r"[A-Za-z]+\.html",href) and href not in self.links,"invalid destination")
            need(all(t!="a" for t,_,_ in self.stack) and any(t=="nav" for t,_,_ in self.stack),"link placement")
            self.links[href]=[]
        else:
            href=None
        need(set(d)<={"class","lang","id","aria-label","aria-labelledby","datetime","scope","colspan","data-position","data-screen"},"hidden or active attribute")
        if "aria-labelledby" in d:
            self.labels.extend(d["aria-labelledby"].split())
        if "id" in d:
            need(d["id"] not in self.ids,"duplicate id")
            self.ids[d["id"]]=[]
        if tag not in ("br","hr"):
            self.stack.append((tag,d.get("id"),href))

    def handle_endtag(self,tag):
        need(self.stack and self.stack.pop()[0]==tag,"unbalanced markup")

    def handle_comment(self,text):
        need(not OPAQUE.search(text),"opaque comment")

    def handle_data(self,text):
        tags=[t for t,_,_ in self.stack]
        if "style" in tags:
            css=re.sub(r"/\*.*?\*/","",text,flags=re.S)
            need(not re.search(r"url\s*\(|image-set\s*\(|@import|expression\s*\(|\\|https?:",css,re.I),"external CSS")
            screen=re.sub(r"@media\s+print\s*\{(?:[^{}]|\{[^{}]*\})*\}","",css)
            screen=screen.replace(".brand span{display:none}","")
            need("a:focus-visible" in screen and "outline:" in screen,"missing keyboard focus")
            need(not re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0[;}]",screen,re.I),"hidden content")
            return
        need(not OPAQUE.search(text),"opaque or active text")
        if "body" in tags:
            self.words.append(text)
            for tag,key,href in self.stack:
                if key:
                    self.ids[key].append(text)
                if href:
                    self.links[href].append(text)
