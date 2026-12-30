"""Static checks of an individual, self-contained, read-only report."""
from html.parser import HTMLParser
import re

SAFE=set("""html head title meta style body main section article header footer div span aside
           h1 h2 h3 h4 h5 h6 p b i strong em small mark time abbr sup sub br wbr hr
           table caption thead tbody tfoot tr th td col colgroup ul ol li dl dd dt
           figure figcaption s blockquote data meter progress code kbd pre svg g path rect line
           polyline polygon circle ellipse text tspan desc defs lineargradient stop clippath""".split())
VOID={"meta","br","wbr","hr","col"}
WANTED={"sizing","return","binding","evidence","pending","pilot"}
BAD_ATTR=set("""href src srcset ping action formaction download srcdoc data manifest background
                autoplay autofocus contenteditable draggable controls popover tabindex accesskey
                aria-controls aria-live inert hidden is""".split())
BAD_CSS=re.compile(r"""@import|@font-face|url\s*\(|(?:image|image-set|cross-fade|paint|element|expression)\s*\(|
                       behavior\s*:|\\|(?:javascript|https?|ftp|file|data|blob):|//|display\s*:\s*none\b|
                       visibility\s*:\s*(?:hidden|collapse)|(?:opacity|font-size)\s*:\s*0(?:\.0+)?(?:px|em|rem|%)?\s*(?:[;}!]|$)""",re.I|re.X)


def need(ok,message):
    if not ok:
        raise ValueError(message)


def normalize(text):
    return " ".join(text.casefold().replace("\u2011","-").replace("\u2010","-").split())


def css(text):
    style=re.sub(r"/\*.*?\*/","",text,flags=re.S)
    need(not BAD_CSS.search(style),"external, active or hidden styling")
    need(not re.search(r"""(?:^|[;{])\s*content\s*:\s*(?!["']{2})[^;}\s]""",style,re.I),"generated copy")


class Page(HTMLParser):
    def __init__(self,html):
        super().__init__(convert_charrefs=True)
        self.ids=set()
        self.stack=[]
        self.parts={key:[] for key in WANTED|{"all"}}
        self.named={}
        self.feed(html)
        self.close()
        need(not self.stack and WANTED<=self.ids,"missing or unclosed section")
        self.text={key:normalize(" ".join(values)) for key,values in self.parts.items()}
        self.fields={key:normalize(" ".join(values)) for key,values in self.named.items()}
        need(all(self.text.values()),"empty visible section")

    def handle_decl(self,decl):
        need(decl.casefold()=="doctype html","unexpected declaration")

    def handle_pi(self,pi):
        raise ValueError("unexpected instruction")

    def handle_starttag(self,tag,attrs):
        data=dict(attrs)
        need(tag in SAFE and len(data)==len(attrs),"active or duplicate markup")
        if "id" in data:
            ident=data["id"]
            need(ident and ident not in self.ids,"duplicate id")
            self.ids.add(ident)
            self.named[ident]=[]
        for name,value in attrs:
            key=name.rsplit(":",1)[-1]
            value=(value or "").strip()
            need(not key.startswith("on") and key not in BAD_ATTR,"active or hidden attribute")
            if key=="role":
                need(value.casefold() in {"presentation","none","img","note","group","list","listitem","region","table","row","cell"},"control role")
            if key=="http-equiv":
                need(tag=="meta" and value.casefold()=="content-security-policy","refresh or redirect")
            if key=="style":
                css(value)
            if name!="xmlns":
                need(not re.search(r"(?:https?|file|ftp|javascript|data|blob):|//|url\s*\(",value,re.I),"resource or URI")
        if tag not in VOID:
            self.stack.append((tag,data.get("id"),tag in {"head","script","title","desc","defs"} or
                               (data.get("aria-hidden") or "").strip().casefold()=="true"))

    def handle_endtag(self,tag):
        if tag not in VOID:
            need(self.stack and self.stack[-1][0]==tag,"unbalanced element")
            self.stack.pop()

    def handle_data(self,text):
        if self.stack and self.stack[-1][0]=="style":
            css(text)
            return
        if any(hidden for _,_,hidden in self.stack):
            return
        self.parts["all"].append(text)
        for _,ident,_ in self.stack:
            if ident in WANTED:
                self.parts[ident].append(text)
            if ident:
                self.named[ident].append(text)
