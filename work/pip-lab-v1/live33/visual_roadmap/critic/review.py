"""Static release-note review. No file reads or writes on import, no browser or network."""
import re
from html.parser import HTMLParser

SAFE = set("""html head title meta style body main section aside article header footer nav div span
h1 h2 h3 h4 h5 h6 p b i strong em small mark time abbr cite code pre br wbr hr
table caption thead tbody tfoot tr th td col colgroup ul ol li dl dd dt figure figcaption
sup sub s u q blockquote address data progress meter svg g path rect line polyline polygon
circle ellipse text tspan desc defs lineargradient stop clippath""".split())
VOID = {"br","hr","wbr","meta","col"}
CONTROL = set("button link tab checkbox switch menuitem combobox listbox option radio searchbox slider spinbutton textbox tree treeitem scrollbar".split())
RESOURCE = set("href src srcset poster action formaction data cite background ping target manifest download usemap longdesc profile icon".split())
CSS_BAD = re.compile(r"@import|url\s*\(|(?:-webkit-)?image-set\s*\(|expression\s*\(|behavior\s*:|javascript\s*:|(?:https?|ftp|data|file):|//|\\",re.I)
HIDE = re.compile(r"(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|opacity\s*:\s*0(?:\.0+)?\s*(?:!important)?(?:;|$)|font-size\s*:\s*0\s*;)",re.I)


def require(ok, what):
    if not ok:
        raise ValueError(what)


class Static(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.stack=[]
        self.rules=set()

    def handle_decl(self, decl):
        require(decl.lower()=="doctype html","Unexpected document declaration")

    def handle_pi(self, data):
        raise ValueError("Unexpected processing instruction")

    def handle_starttag(self, tag, attrs):
        require(tag in SAFE,"Interactive or unsupported element "+tag)
        seen=set()
        skip=tag in {"head","style","title","desc","defs"}
        attr=dict(attrs)
        for key,raw in attrs:
            val=raw or ""
            k=key.rsplit(":",1)[-1]
            require(key not in seen,"Duplicate attribute")
            seen.add(key)
            require(not (k.startswith("on") or k in RESOURCE or k in {
                "autofocus","contenteditable","draggable","tabindex","accesskey",
                "popover","popovertarget","form","controls","autoplay","aria-controls","is"
            }),"Active or external attribute "+key)
            if k=="http-equiv":
                require(tag=="meta" and val.casefold()=="content-security-policy","Meta refresh or other directive")
            if key=="role":
                require(not CONTROL.intersection(val.lower().split()),"Control role")
            if key=="aria-live":
                require(val=="off","Live region")
            if key=="style":
                self.css(val)
                skip |= bool(HIDE.search(val))
            if key=="hidden" or key=="aria-hidden" and val.lower()=="true":
                skip=True
            if key!="xmlns":
                require(not re.search(r"(?:javascript|https?|file|data|ftp):|//|url\s*\(",val,re.I),"External reference")
        cls=set((attr.get("class") or "").split())
        selector={tag,"#"+(attr.get("id") or "")}|{"."+c for c in cls}
        if tag not in VOID:
            self.stack.append((tag,skip,selector))

    def handle_endtag(self,tag):
        if tag not in VOID:
            require(bool(self.stack) and self.stack[-1][0]==tag,"Unbalanced markup at "+tag)
            self.stack.pop()

    def css(self,text):
        text=re.sub(r"/\*.*?\*/","",text,flags=re.S)
        require(not CSS_BAD.search(text),"External, escaped or active styles")
        for sels,body in re.findall(r"([^{}]+)\{([^{}]*)\}",text):
            if HIDE.search(body):
                self.rules.update(x.strip() for x in sels.split(","))

    def handle_data(self,text):
        if self.stack and self.stack[-1][0]=="style":
            self.css(text)
        elif not any(flag for _,flag,_ in self.stack):
            self.parts.append((text,set().union(*(sels for _,_,sels in self.stack))))

    def words(self):
        require(not self.stack,"Unclosed markup")
        return " ".join(" ".join(s for s,sel in self.parts if not sel.intersection(self.rules)).split())


def check(html: str,pending: bool=True):
    """Raise ValueError on unsafe content or an unsupported claim. Return True on acceptance."""
    require(type(html) is str and type(pending) is bool,"Expected HTML text and a boolean mode")
    doc=Static()
    doc.feed(html)
    doc.close()
    text=doc.words()
    t=text.casefold()
    require(not re.search(r"(?:https?|ftp|file)://|\bwww\.",t),"External reference in text")
    claim=re.sub(r"\b(?:no|without|does not|not) (?:live updates?|auto[- ]?refresh(?:es)?|real[- ]time updates?)\b","",t)
    require(not re.search(r"\b(?:updating live|updates? live|live[- ](?:updates?|updating|feed|dashboard)|real[- ]time updates?|auto[- ]?(?:refresh|update)\w*|(?:refreshes|updates) (?:every|automatically)|next refresh|streaming now)\b",claim),"Live update claim")
    fmt=r"\s*(?:/|of)\s*"
    def ratio(a,b):
        return r"(?<![\d.])"+str(a)+fmt+str(b)+r"(?!\d)"
    require(re.search(r"(?:checks complete|milestone|step).{0,30}"+ratio(1,4),t),"Missing one of four milestone")
    require(re.search(r"\bsales?\b.{0,20}"+ratio(0,100),t),"Missing zero of 100 sales")
    require(re.search(r"(?:resum\w*|recover\w*|return\w*|independent\w*)[^.]{0,75}before (?:the )?release",t),"Recovery must precede release")
    first=re.search(r"\b17,?664\b",t)
    recovered=re.search(r"\b17,?683\b",t)
    post=re.search(r"\bafter (?:the )?release\b",t)
    require(first and recovered and post and first.start()<recovered.start()<post.start(),"Cycle order or release label")
    before=t[first.end():recovered.start()]
    later=t[recovered.end():post.start()]
    for section, reports, checked, candidates, pairs in [(before,0,0,3,0),(later,2,1,2,1)]:
        require(re.search(r"\breports?\s*[:\u00b7]?\s*"+ratio(reports,candidates),section),"Wrong report count")
        require(re.search(r"\bcheck(?:s|ed)?\s*[:\u00b7]?\s*"+ratio(checked,candidates),section),"Wrong number checked")
        require(re.search(r"\bpairs?\s*[:\u00b7]?\s*"+str(pairs)+r"(?![\d.])",section),"Wrong pair count")
    require(re.search(r"\bmacro\b.{0,28}\bveto\w*",t),"Missing macro veto")
    require(re.search(r"\bnatural recovery\b|\bon (?:its|their) own\b|\bindependent recovery\b",t),"Identify pre-release recovery as independent")
    replay=re.search(r"\btimeout[- ]replay\b",t)
    require(replay,"Identify the offline replay")
    part=re.split(r"\b(?:research milestone|timeout[- ]replay)\b",t[post.end():],maxsplit=1)[0]
    placeholder="awaiting the first scan"
    new_cycle=re.search(r"\bcycle\s*#?\s*([\d,]+)\b",part)
    if pending:
        require(placeholder in part and t.count(placeholder)==1,"Missing pending label")
        require(not new_cycle and not re.search(r"\b\d+"+fmt+r"\d+\b|\b(?:\d+|zero|one|no)\s+(?:quote )?(?:pairs?|reports?|checked|candidates?)\b",part),"Unconfirmed post-release figures")
        require(not re.search(r"\b(?:pairs?|reports?|checked|candidates?)\s*[:\u00b7]?\s*(?:\d+|zero|one)\b",part),"An unknown count cannot be reported as zero")
    else:
        require(placeholder not in t and new_cycle and int(new_cycle[1].replace(",",""))>17683,"Missing or stale first post-release cycle")
    narrative=t[replay.end():]
    require(re.search(r"original (?:rule|version)\s*[:\u00b7]?\s*227\b",narrative) and re.search(r"revised (?:rule|version)\s*[:\u00b7]?\s*5\b",narrative),"Replay numbers or labels")
    require(re.search(r"repeat penalt(?:y|ies)",narrative) and re.search(r"(?:cannot|can.t|does not|no|not|unknown|did not)[^.]{0,65}trades?",narrative),"The replay counts penalties and cannot establish trades")
    require(not re.search(r"\b(?:222|227|5) (?:recovered )?(?:trades?|sales?|fills?)\b|\b(?:recovered|restored|saved) (?:222|227|5)\b",t),"False recovered trades claim")
    return True
