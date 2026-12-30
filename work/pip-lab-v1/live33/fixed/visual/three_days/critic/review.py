"""Self-contained local publication check. Python 3.12 -B -I -S, standard library only."""
from decimal import Decimal as D
from functools import cache
from html.parser import HTMLParser
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
facts=cache(run_path(str(HERE/"evidence.py"))["facts"])
TAGS=set(("html head title meta style body main header footer div section h1 h2 p b i strong span "
          "table thead tbody tr th td").split())


def need(test,why):
    if not test:
        raise ValueError(why)


class Page(HTMLParser):
    def __init__(self,html):
        super().__init__()
        self.ids={}
        self.words=[]
        self.stack=[]
        self.references=set()
        self.csp=0
        self.feed(html)
        self.close()
        need(self.csp==1 and not self.stack and self.references<=set(self.ids),"missing labels or policy")
        self.text=" ".join(" ".join(self.words).lower().split())
        self.data={k:" ".join(v).strip() for k,v in self.ids.items()}

    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        need(tag in TAGS and len(d)==len(attrs),"active markup")
        if tag=="meta":
            need(set(d)<={"name","content","charset","http-equiv"},"unexpected metadata")
            if "http-equiv" in d:
                need(d["http-equiv"].lower()=="content-security-policy" and
                     d["content"]=="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'","metadata")
                self.csp+=1
            return
        if tag=="div" and d=={"class":"split","aria-hidden":"true"}:
            d.pop("aria-hidden")
        need(set(d)<={"class","lang","id","aria-label","aria-labelledby","scope"},"link, resource or hidden text")
        if "id" in d:
            need(d["id"] not in self.ids,"duplicate identifier")
            self.ids[d["id"]]=[]
        self.references.update(d.get("aria-labelledby","").split())
        self.stack.append((tag,d.get("id")))

    def handle_endtag(self,tag):
        need(self.stack and self.stack.pop()[0]==tag,"malformed document")

    def handle_data(self,value):
        tags=[t for t,_ in self.stack]
        if "style" in tags:
            css=re.sub(r"/\*.*?\*/","",value,flags=re.S).lower()
            need(not re.search(r"@import|url\s*\(|image-set\s*\(|\\|expression\s*\(|https?:|data:|content\s*:\s*['\"]",css),"CSS resource")
            need(not re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0\s*[;}]",css),"hidden content")
        if "body" in tags:
            self.words.append(value)
            for _,key in self.stack:
                if key:
                    self.ids[key].append(value)


def check(html):
    rows=facts()
    page=Page(html)
    t,d=page.text,page.data
    for phrase in ("historical simulation","rule rejected","no $8 account reached $11 in these simulations",
                   "realized profit in every run","planned hold for one purchase","15% price drop",
                   "earlier sale","no 72-hour period earned the $3 needed","no sales in the first three days",
                   "$8 realized balance","completed sales","hour 73","hour 72","tied up in sol","one zec sale",
                   "stake returned","28 sep","1 oct 2025","19:00 utc","hindsight","ongoing run","21 sep 2026",
                   "487 days","1 aug 2025 through 30 nov 2026","122 days","separate reset","1 aug through 30 nov 2026",
                   "only one position could be open","the 42¢ minimum was before costs",
                   "total cost was capped at the lower of 62¢ and 10% of free cash",
                   "base charged 0.1% commission each way and worsened each price by 0.1% before rounding against the order",
                   "extra added 0.02¢ each way","100 sales","both binance restarts lost money",
                   "removing zec","below $8","histories overlap","cannot establish real trade prices or future returns"):
        need(phrase in t,"missing scope "+phrase)
    need(re.search(r'<h2>Peak realized balance</h2>\s*<strong id="peak">',html),"peak scope")
    need(re.search(r'<h2>Best closing cash</h2>\s*<strong id="finish">',html),"closing scope")
    need(not re.search(r"\b(?:guaranteed|approved|live profits|expected profit|independent trials)\b",t),"unsupported claim")
    need(html.count('scope="col"')==8 and html.count('scope="row"')==8,"table headers")
    need(html.count('<div class="split" aria-hidden="true"><i></i><i></i></div>')==1,"decoration")
    def dollars(x):
        return "$"+format(D(x),".2f")
    def cents(x):
        return f"{D(x)*100:.2f}¢"
    win=rows["full|kucoin|0"]
    start=win["best"]["start"]
    end=win["best"]["end"]
    expected=dict(first="0¢",best=cents(win["best"]["net"]),peak=dollars(win["peak"]),finish=dollars(win["close"]),
                  before=dollars(start["realized_balance"]),after=dollars(end["realized_balance"]),
                  stake=cents(start["open_debit"]),profit=cents(win["best"]["net"]),tied="59¢",free="$7.41",
                  back=dollars(D(end["free_cash"])-D(start["free_cash"])))
    for key,row in rows.items():
        prefix=key.replace("|","-")
        expected[prefix+"-sales"]=str(row["sales"])
        expected[prefix+"-gain"]=cents(row["best"]["net"])
        expected[prefix+"-close"]=dollars(row["close"])
    for k,value in expected.items():
        need(d.get(k)==value,"wrong field "+k)
    return True


def run():
    source=(HERE.parent/"ThreeDays.html").read_text(encoding="utf8")
    check(source)
    cases=[source.replace("</body>",tag+"</body>") for tag in
           ('<a href="Lab.html">Lab</a>','<script></script>','<base href="//invalid">',
            '<img src="remote.jpg">','<style>@import "x"</style>','<style>p{background:url(x)}</style>',
            '<style>p{display:none}</style>','<iframe></iframe>','<form></form>','<button></button>',
            '<meta http-equiv="refresh">','<link rel="stylesheet" href="x.css">','<p>Guaranteed profit</p>')]
    cases.extend(source.replace(x,y,1) for x,y in [
        ('id="first">0¢','id="first">62.15¢'),('id="profit">62.15¢','id="profit">$1.24'),
        ('id="finish">$10.21','id="finish">$11.00'),('id="peak">$10.29','id="peak">$10.21'),
        ('id="full-kucoin-0-sales">91','id="full-kucoin-0-sales">100'),
        ('id="restart-binance-0-close">$7.97','id="restart-binance-0-close">$8.97'),
        ('<footer>','<footer hidden>'),('1 Aug 2025','1 Aug 2026'),('Rule rejected','Rule approved'),
        ('hindsight','advance'),('0.02¢','2¢'),('100 sales','90 sales')])
    for n,s in enumerate(cases,1):
        try:
            check(s)
        except ValueError:
            continue
        raise AssertionError(f"accepted alteration {n}")
    print("PASS 8 histories, 35 displayed values, no links or external assets,",len(cases),"alterations rejected")
    return True


if __name__=="__main__":
    run()
