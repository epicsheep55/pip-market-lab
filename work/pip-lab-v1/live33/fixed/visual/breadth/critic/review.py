"""Offline coverage-page audit. No browser or third-party packages."""
from html.parser import HTMLParser
from functools import cache
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
facts=cache(run_path(str(HERE/"evidence.py"))["facts"])
TAGS=set("html head meta title style body header nav main h1 h2 h3 section article p b i strong em mark small div span a ol li aside footer time dl dt dd br hr".split())
LINKS={"Roadmap.html":"roadmap","PriceComparison.html":"comparison"}


def need(condition,label):
    if not condition:
        raise ValueError(label)


class Page(HTMLParser):
    def __init__(self,html):
        super().__init__()
        self.stack=[]
        self.words=[]
        self.links={}
        self.slots=[]
        self.list=False
        self.counts={}
        self.marker=None
        need(html.count('<div class="split" aria-hidden="true"><i></i><i></i></div>')==1,"decorative split only")
        need("default-src 'none'" in html and "base-uri 'none'" in html and "form-action 'none'" in html,"offline policy")
        self.feed(html)
        self.close()
        need(not self.stack and self.list and set(self.links)==set(LINKS),"structure")
        for dest,label in LINKS.items():
            need(label in " ".join(self.links[dest]).lower(),"misleading caption")
        self.text=" ".join(" ".join(self.words).lower().split())

    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        need(tag in TAGS and len(d)==len(attrs),"element or duplicate attribute")
        if tag=="meta":
            need(d.get("http-equiv","content-security-policy").lower()=="content-security-policy","refresh")
            need(set(d)<={"http-equiv","content","charset","name"},"meta attribute")
            return
        if tag=="a":
            dest=d.pop("href",None)
            need(dest in LINKS and dest not in self.links and "a" not in self.stack,"unexpected destination")
            self.links[dest]=[]
        if tag=="div" and d=={"class":"split","aria-hidden":"true"}:
            d.pop("aria-hidden")
        need(set(d)<={"class","id","lang","aria-label","aria-labelledby","data-screen","datetime"},"active or hidden attribute")
        if d.get("id") in {"ranked","hinted","picked","added","appearances","repeats"}:
            need(d["id"] not in self.counts and not self.marker,"duplicate count")
            self.marker=d["id"]
            self.counts[self.marker]=""
        if tag=="ol":
            need(not self.list and d.get("aria-label")=="Screens 1 to 4 had the extra coin’s activity hint. Only screen 7 had a replaceable repeat.","timeline description")
            self.list=True
        if tag=="li":
            need(self.stack[-1:]==["ol"],"misplaced screen")
            self.slots.append([d.get("data-screen"),d.get("class"),""])
        if tag not in {"br","hr"}:
            self.stack.append(tag)

    def handle_endtag(self,tag):
        need(self.stack and self.stack.pop()==tag,"mismatched markup")
        self.marker=None

    def handle_data(self,text):
        if "style" in self.stack:
            css=re.sub(r"/\*.*?\*/","",text,flags=re.S)
            css=re.sub(r"@media\s+print\s*\{(?:[^{}]|\{[^{}]*\})*\}","",css)
            need(not re.search(r"url\s*\(|@import|image-set\s*\(|\\|expression\s*\(",text,re.I),"CSS dependency")
            css=css.replace(".head p{display:none}","").replace(".brand span{display:none}","")
            need(not re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:;|})",css,re.I),"hidden screen content")
        if "body" not in self.stack:
            return
        self.words.append(text)
        if self.marker:
            self.counts[self.marker]+=text.strip()
        if "a" in self.stack:
            self.links[next(reversed(self.links))].append(text)
        if "li" in self.stack:
            self.slots[-1][2]+=text.strip()


def check(html):
    rows=facts()
    page=Page(html)
    t=page.text
    need(page.counts==dict(ranked="45",hinted="13",picked="12",added="0",appearances="36",repeats="24"),"count mismatch")
    need(page.slots==[[str(i),"hint" if i<=4 else "slot" if i==7 else "idle",str(i)]
                      for i in range(1,len(rows)+1)],"timeline mismatch")
    for phrase in ("30 dec 2026","14:47:20–14:52:50 utc","why the rotation rule added no new coins","first slot","every first pick",
                   "screens 1–4","screen 5","second slot on screen 7","all five coins","earlier screens",
                   "both rules made the same picks","same order on every screen","12 first picks","24 repeats","zero permitted swaps",
                   "all 12 screens had partial coverage","no jupiter requests or trades","cannot establish risk, safety or earnings",
                   "earlier pricing test","8 distinct coins","different window","cannot measure a gain from rotation",
                   "no market credit or trading permissions changed"):
        need(phrase in t,"missing "+phrase)
    need(t.count("jupiter")==1 and not re.search(r"\b(winner|outperformed|profit|approved|authorized|guaranteed|live updates)\b",t),"unsupported inference")
    return True


def negatives(html):
    mutations=[html.replace("</body>",tag+"</body>") for tag in [
        '<script></script>','<a href="Other.html">Results</a>','<meta http-equiv="refresh">',
        '<base href="/">','<img src="pixel.png">','<style>@import "x.css"</style>',
        '<style>nav{display:none}</style>','<style>p{background:url(other)}</style>',
        '<p>Jupiter had a quote.</p>','<p>Profit approved</p>','<form></form>']]
    mutations+=[html.replace('href="Roadmap.html"',f'href="{p}Roadmap.html"') for p in
                ("../","./","..\\","%2e%2e/","//example.invalid/","D:/","file:///","javascript:")]
    mutations+=[html.replace(a,b,1) for a,b in [
        ('<a ','<a hidden '),('<nav ','<nav onclick="go()" '),('id="added">0','id="added">4'),
        ('data-screen="7"','data-screen="6"'),('class="slot"','class="idle"'),
        ('8 distinct coins','12 distinct coins'),('partial coverage','full coverage')]]
    for n,case in enumerate(mutations,1):
        try:
            check(case)
        except ValueError:
            continue
        raise AssertionError(f"accepted alteration {n}")
    return len(mutations)


if __name__=="__main__":
    source=(HERE.parent/"Coverage.html").read_text(encoding="utf-8")
    check(source)
    print("PASS discovery record, timeline and two local links,",negatives(source),"alterations rejected")
