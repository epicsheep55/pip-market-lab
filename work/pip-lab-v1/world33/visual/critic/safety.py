"""Inert HTML, script, focus and policy inspection. No evaluation of dashboard code."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import json
import re

VOID={"meta","br","wbr","hr","input","col"}
RELATED={"ThreeDays.html":"Three-day hold","Companies.html":"Companies","Lab.html":"$8 lab",
         "Holdings.html":"Public holdings","Participation.html":"Startups"}
TOP={"Holdings.html","Participation.html"}
EXTERNAL={"script-src-elem","style-src-elem","script-src-attr","style-src-attr","worker-src","manifest-src",
          "connect-src","default-src","base-uri","form-action","navigate-to","font-src","img-src","media-src",
          "frame-src","object-src","prefetch-src","child-src"}


def need(condition,why):
    if not condition:
        raise ValueError(why)


def digest(text):
    return "'sha256-"+b64encode(sha256(text.encode("utf8")).digest()).decode("ascii")+"'"


def unique(pairs):
    need(len(dict(pairs))==len(pairs),"duplicate key")
    return dict(pairs)


def invalid(_):
    raise ValueError("non-finite number")


class Page(HTMLParser):
    def __init__(self,html):
        super().__init__()
        self.stack=[]
        self.ids={}
        self.controls=[]
        self.labels=set()
        self.ref=set()
        self.policy={}
        self.scripts=[]
        self.styles=[]
        self.data=[]
        self.tags=[]
        self.text=[]
        self.buttons=[]
        self.dialogs=[]
        self.links=[]
        self.top=set()
        self.footer=set()
        self.captions=[]
        self.fragments=set()
        self.feed(html.replace("\r\n","\n").replace("\r","\n"))
        self.close()
        need(not self.stack,"unclosed element")
        need(self.top==(self.footer&TOP),"quick link missing corresponding footer or vice versa")
        need(self.fragments=={"#search","#top","#listings","#sources","sourceHint"},"missing section link")
        for name,words in self.captions:
            need("".join(words).strip()==RELATED[name],"unexpected link label")
        need(len(self.data)==len(self.scripts)==len(self.styles)==1,"unexpected script, data or stylesheet count")
        need(self.ref<=set(self.ids),"invalid accessible reference")
        for k in ("default-src","base-uri","form-action"):
            need(self.policy.get(k)==["'none'"],"missing isolation "+k)
        for k,v in self.policy.items():
            if k in ("style-src","script-src"):
                continue
            need(k in EXTERNAL and v==["'none'"],"additional directive "+k)
        self.js=self.scripts[0]
        self.css=self.styles[0]
        need(self.policy.get("script-src")==[digest(self.js)],"script integrity")
        need(self.policy.get("style-src")==[digest(self.css)],"style integrity")
        css=re.sub(r"/\*.*?\*/","",self.css,flags=re.S)
        need(not re.search(r"\\|url\s*\(|image-set\s*\(|@import|expression\s*\(",css,re.I),"external styling")
        need(not re.search(r"\b(?:fetch|import|eval|Function|postMessage|open|sendBeacon)\s*\(|\b(?:XMLHttpRequest|WebSocket|"
                           r"EventSource|localStorage|sessionStorage|indexedDB|cookie|serviceWorker|innerHTML|"
                           r"outerHTML|insertAdjacentHTML|srcdoc|createContextualFragment)\b|\blocation\s*[.=]|document\.write|https?:",self.js),
             "active connection, storage or HTML sink")
        need(not set("<>&\u2028\u2029").intersection(self.data[0]),"unescaped snapshot boundary")
        self.snapshot=json.loads(self.data[0],object_pairs_hook=unique,parse_constant=invalid)
        need(type(self.snapshot) is dict,"snapshot object")

    def handle_starttag(self,tag,attrs):
        d=unique(attrs)
        self.tags.append(tag)
        need(tag not in {"area","base","form","link","img","object","applet","iframe","frame","embed",
                         "audio","video","track","source","portal","foreignobject","picture","math","use"},"resource or active tag")
        if tag=="a":
            need(set(d)<={"href","id","class","hidden"} and "href" in d,"link attributes")
            need(not any(k=="a" for k,_ in self.stack),"nested link")
            if d["href"].startswith("#"):
                self.ref.add(d["href"][1:])
                place=d["href"]
                if place=="#sources" and d.get("id")=="sourceHint":
                    place="sourceHint"
                elif place in ("#sources","#listings"):
                    need(self.stack[-1:]==[("nav","nav")],"header fragment misplaced")
                elif place=="#search":
                    need(d.get("id")=="skip","skip target misplaced")
                elif place=="#top":
                    need(("section","sources") in self.stack,"return link misplaced")
                else:
                    raise ValueError("unexpected fragment")
                need(place not in self.fragments,"duplicate fragment")
                self.fragments.add(place)
            else:
                name=d["href"]
                need(set(d)=={"href"} and name in RELATED,"unsafe sibling link")
                if self.stack[-1:]==[("nav","nav")]:
                    need(name in TOP and name not in self.top and ("header",None) in self.stack,
                         "unexpected or duplicate page-top link")
                    self.top.add(name)
                else:
                    need([x for x,_ in self.stack[-2:]]==["footer","nav"] and name not in self.footer,
                         "misplaced or duplicate footer link")
                    self.footer.add(name)
                self.captions.append((name,[]))
            self.links.append(d["href"])
        for key,v in attrs:
            if key=="href" and tag=="a":
                continue
            need(not key.startswith("on") and key not in {"href","src","srcset","action","formaction","style","srcdoc",
                 "xlink:href","poster","ping","background","data-audit-break"},"unsafe attribute")
            need("data-audit-break" not in (v or ""),"marker escaped snapshot")
        if tag=="meta" and "http-equiv" in d:
            need(not self.policy and d["http-equiv"].lower()=="content-security-policy","unexpected metadata")
            policies=[directive.split() for directive in d["content"].split(";") if directive.strip()]
            self.policy=unique([(entry[0],entry[1:]) for entry in policies])
        if tag in ("script","style"):
            need(self.policy,"late policy")
            if tag=="script" and d.get("id")=="snapshot":
                need(d=={"id":"snapshot","type":"application/json"},"data may execute")
                self.data.append("")
            elif tag=="script":
                need(not d,"unexpected script attributes")
                self.scripts.append("")
            else:
                need(not d,"unexpected style attributes")
                self.styles.append("")
        if "id" in d:
            need(d["id"] not in self.ids,"duplicate id")
            self.ids[d["id"]]=(tag,d,[])
        if tag=="label" and "for" in d:
            self.labels.add(d["for"])
            self.ref.add(d["for"])
        for k in ("aria-labelledby","aria-describedby","aria-controls"):
            self.ref.update(d.get(k,"").split())
        if tag in ("input","button","select","textarea"):
            self.controls.append((tag,d,any(u=="label" for u,_ in self.stack)))
        if tag=="button":
            self.buttons.append((d,[]))
        if tag=="dialog":
            self.dialogs.append(d)
        if tag not in VOID:
            self.stack.append((tag,d.get("id")))

    def handle_endtag(self,tag):
        need(self.stack and self.stack.pop()[0]==tag,"unbalanced "+tag)

    def handle_data(self,text):
        if not self.stack:
            return
        tag,key=self.stack[-1]
        if tag=="script" and key=="snapshot":
            self.data[-1]+=text
            return
        if "data-audit-break" in text:
            need(tag=="p","untrusted marker outside JSON or escaped credit")
        if tag=="script":
            self.scripts[-1]+=text
        elif tag=="style":
            self.styles[-1]+=text
        elif any(t=="body" for t,_ in self.stack):
            self.text.append(text)
            if tag=="a" and self.links[-1] in RELATED:
                self.captions[-1][1].append(text)
            if any(t=="button" for t,_ in self.stack):
                self.buttons[-1][-1].append(text)
            for t,n in self.stack:
                if n:
                    self.ids[n][-1].append(text)
