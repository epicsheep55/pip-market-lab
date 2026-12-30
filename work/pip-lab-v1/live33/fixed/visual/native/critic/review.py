"""Offline verification for NativeTest.html. No page script is executed."""
from functools import cache
from fractions import Fraction as F
from math import ceil
from html.parser import HTMLParser
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
facts=cache(run_path(str(HERE/"proof.py"))["facts"])
LINKS=["Roadmap.html","EightDollars.html","Coverage.html"]
TAGS=set(("html head title meta style body main article header footer nav section aside div span time "
          "h1 h2 h3 h4 p ul ol li i em b strong small hr br a dl dt dd table caption thead tbody tr th td").split())


def need(condition,what):
    if not condition:
        raise ValueError(what)


class Page(HTMLParser):
    def __init__(self,html):
        super().__init__()
        self.links={}
        self.ids={}
        self.words=[]
        self.stack=[]
        self.feed(html)
        self.close()
        need(not self.stack and list(self.links)==LINKS,"links or unclosed element")
        self.text=" ".join(" ".join(self.words).lower().split())
        self.sections={k:" ".join(" ".join(v).lower().split()) for k,v in self.ids.items()}
        need(all("".join(v).strip() for v in self.links.values()),"missing caption")

    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        need(len(attrs)==len(d) and tag in TAGS,"unexpected element or duplicate attribute")
        if tag=="meta":
            need(set(d)<={"charset","http-equiv","content","name"} and
                 d.get("http-equiv","content-security-policy").lower()=="content-security-policy","metadata")
            return
        if tag=="a":
            path=d.pop("href",None)
            need(path in LINKS and path not in self.links,"bad destination")
            need(not any(k=="a" for k,v in self.stack),"nested link")
            self.links[path]=[]
        if "id" in d:
            need(d["id"] not in self.ids,"duplicate id")
            self.ids[d["id"]]=[]
        need(set(d)<={"id","class","aria-label","aria-labelledby","scope","datetime","lang","colspan"},"hidden or active attribute")
        if tag not in {"br","hr"}:
            self.stack.append((tag,d.get("id")))

    def handle_endtag(self,tag):
        need(self.stack and self.stack.pop()[0]==tag,"malformed markup")

    def handle_data(self,text):
        tags=[k for k,v in self.stack]
        if "style" in tags:
            css=re.sub(r"/\*.*?\*/","",text,flags=re.S)
            need(not re.search(r"url\s*\(|image-set\s*\(|@import|\\|expression\s*\(",css,re.I),"active style")
            screen=re.sub(r"@media\s+print\s*\{(?:[^{}]|\{[^{}]*\})*\}","",css)
            screen=screen.replace(".brand span{display:none}","")
            need(not re.search(r"display\s*:\s*none|opacity\s*:\s*0[;}]|visibility\s*:\s*hidden",screen,re.I),"hidden text")
        if "body" in tags:
            self.words.append(text)
            for k,n in self.stack:
                if k=="a":
                    self.links[next(reversed(self.links))].append(text)
                if n:
                    self.ids[n].append(text)


def check(html):
    need("default-src 'none'" in html and "base-uri 'none'" in html,"offline policy")
    totals,cash=facts()
    page=Page(html)
    need(["".join(v) for v in page.links.values()]==["Roadmap","$8 plan","Coverage"],"misleading labels")
    t=page.text
    data=page.sections
    def money(key,micro):
        raw=data.get(key,"")
        need(re.fullmatch(r"\d+(?:\.\d+)?¢",raw) and F(raw[:-1])*10000==micro,key)
    money("target",570000)
    money("reference-gross",610000)
    money("ceiling-gross",576000)
    for method,lot in (("order","595,560"),("build","595,500")):
        need(data[method+"-lot"]==lot,"changed lot")
        for name,value in zip((method+"-reverse","reference-"+method,"ceiling-"+method),totals[method],strict=True):
            money(name,value)
    for i,total in enumerate(cash):
        deposit=F(754475*60*i,1000)
        money(f"held-{i}",deposit)
        money(f"reference-{i}",ceil(640000+deposit))
        money(f"ceiling-{i}",total)
    need(data["flow"].startswith("simulated step order 0.74% build 0.75%") and
         data["cost"].startswith("deposits held reference ceiling"),"column ordering")
    need("none of its five price checks used the $8 plan" in t or
         "calculated $8 sizes but requested prices only for the disconnected $10 plan" in t,"historic size confusion")
    for part in ("30 dec 2026","offline simulation","separate component tests","95% recovery","60¢ back after costs",
                 "disconnected $10 plan","50¢ minimum ruled out 40¢","$7.40 in modeled cash","60¢ where the $10 plan selected 75¢",
                 "80¢ cap before fees","public evidence for the highest tier","fictional $1 token","exact minimum quantity",
                 "both miss 57¢","both clear 57¢","two fee estimates are alternatives","both checks exclude setup deposits",
                 "$1 per usdc and $60 per sol","50,000 lamports per leg","754,475 lamports","no refund is assumed",
                 "extra illustration outside the registered cases","69.3537¢ entry fits the 80¢ cap","fails a separate opening",
                 "missing setup stays unresolved","reserve sets the size","case stays on hold","lab examples only",
                 "do not establish an end-to-end result","no provider quote","no market evidence or paper sales",
                 "no trading permissions changed"):
        need(part in t,"missing "+part)
    need(not re.search(r"\b(?:profitable|guaranteed profit|approved|market ready|live trading enabled|end-to-end success)\b",t),"false assurance")
    return True


def negatives(html):
    bad=[html.replace("</body>",s+"</body>") for s in (
        '<script></script>','<meta http-equiv="refresh">','<base href="../">','<form></form>',
        '<a href="Other.html">Next</a>','<img src="other.png">','<style>nav{display:none}</style>',
        '<style>p{background:url(hidden)}</style>','<style>@import "hidden"</style>','<p>End-to-end success</p>')]
    bad+=[html.replace("Roadmap.html",p+"Roadmap.html") for p in
          ("../","./","..\\","//example.invalid/","D:/","%2e%2e/","file:///","javascript:")]
    bad+=[html.replace(a,b,1) for a,b in [
        ('<a ','<a hidden '),('<nav ','<nav onclick="go()" '),('595,560','595,500'),('0.74%','0.75%'),
        ('59.1153¢','59.1034¢'),('55.1034¢','58.5034¢'),('60.6¢','60¢'),('65.1269¢','65.1268¢'),
        ('4.52685¢','4.5268¢'),('Missing setup stays unresolved','No deposit applies'),
        ('are <b>alternatives','are <b>cumulative'),('do not establish','establish')]]
    for i,case in enumerate(bad,1):
        try:
            check(case)
        except (ValueError,KeyError):
            continue
        raise AssertionError(f"accepted alteration {i}")
    return len(bad)


if __name__=="__main__":
    source=(HERE.parent/"NativeTest.html").read_text(encoding="utf8")
    check(source)
    print("PASS separate modeled costs, original sizes, lab status, three relative links,",negatives(source),"alterations rejected")
