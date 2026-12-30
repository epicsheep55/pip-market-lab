"""Call run(render) from the display owner, or pass existing HTML to check(html)."""
from collections import Counter
from copy import deepcopy
from datetime import date
from decimal import Decimal as D
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
guard=run_path(str(HERE/"safety.py"))
tests=run_path(str(HERE/"cases.py"))
sales=run_path(str(HERE/"sales.py"))
Page,need=guard["Page"],guard["need"]
KINDS={"close","delayed","holding","reference","none"}
ROW=set("source price_source name symbol venue sector isin issuer_id timing country kind price_kind price currency asof age prior prior_asof volume group why conflict".split())
ROW.update(sales["FIELD"])
ROW.add("sector_source")
SOURCE=set("source status asof retrieved_utc scope units terms limitations sources rows".split())


def units(x):
    return x is None or (type(x) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",x) and D(x)>0)


def labels(page):
    for tag,d,wrapped in page.controls:
        if tag!="button":
            need(wrapped or d.get("id") in page.labels or d.get("aria-label") or d.get("aria-labelledby"),"unnamed control")
    for d,words in page.buttons:
        need("".join(words).strip() or d.get("aria-label") or d.get("aria-labelledby"),"unnamed button")
    need(len(page.dialogs)==1 and all(d.get("aria-label") or d.get("aria-labelledby") for d in page.dialogs),"unnamed dialog")
    need("showModal" in page.js and ".close(" in page.js,"inaccessible details")
    need(":focus" in page.css,"missing focus styling")
    for key in ("interactive","skip","nav"):
        need("hidden" in page.ids[key][1],"visible disabled navigation")
    need(page.ids["range"][1].get("aria-live")=="polite","filter count not announced")
    need(page.tags.count("th")>=7 and "noscript" in page.tags,"missing headers or fallback")
    need(set(re.findall(r"by\('([\w-]+)'\)",page.js))<=set(page.ids),"unresolved script control")
    need("aria-haspopup" in page.js and "dialog" in page.js and "aria-pressed" in page.js,"dynamic control semantics")
    need("textContent" in page.js and "bdi" in page.js,"untrusted or bidirectional labels")
    need("[hidden]{display:none!important}" in page.css and ".skip:focus" in page.css,"hidden navigation fallback")
    need(page.ids["search"][1].get("aria-keyshortcuts")=="Alt+/" and "&&e.altKey" in page.js,"shortcut mismatch")
    need(page.ids["search"][1].get("maxlength")=="512","search cap")
    need(r"const missing='\u0001';" in page.js,"sector fallback collides with source text")
    need("original rows reported" in page.js,"source count discrepancy omitted")


def check(html):
    page=Page(html)
    data=page.snapshot
    need(data["mode"] in ("synthetic","observed"),"unrecognized source mode")
    visible=" ".join(" ".join(page.text).lower().split())
    need(("synthetic preview" in visible)==(data["mode"]=="synthetic"),"mode mixup")
    need("share classes" in visible and "overlap" in visible,"missing listing caveat")
    need("100 agorot per shekel" in visible and "no currency conversion" in visible,"unit ambiguity")
    need("do not establish a trade or a profit" in visible,"missing limitation")
    rows,receipts=data["rows"],data["sources"]
    need(type(rows) is list and type(receipts) is list,"data shape")
    counts=Counter(row["source"] for row in rows)
    need(len({s["source"] for s in receipts})==len(receipts),"duplicated source receipt")
    need(set(counts)<={s["source"] for s in receipts},"row without receipt")
    for receipt in receipts:
        need(set(receipt)<=SOURCE,"extra source data")
        if data["mode"]=="observed":
            need(not re.search(r"(^|[._-])(?:synthetic|mock|fixture|test)([._-]|$)",receipt["source"],re.I),"fixture in observed data")
        need(receipt["status"] in ("ok","partial","unavailable","unknown"),"availability status")
        need(all(v.startswith("https://") and "?" not in v and "#" not in v for v in receipt["sources"]),"unfiltered reference")
    index={s["source"]:s for s in receipts}
    tally=Counter()
    for row in rows:
        need(set(row)<=ROW,"extra row data")
        sales["validate"](row,index)
        kind=row["price_kind"]
        price=row.get("price")
        need(kind in KINDS and units(price) and units(row.get("prior")),"invalid units")
        need(row.get("volume") is None or re.fullmatch(r"\d+(?:\.\d+)?",str(row["volume"])),"invalid volume")
        if price is not None:
            need(re.fullmatch("[A-Z]{3}",row.get("currency") or ""),"missing units")
            need(kind!="none" and row["asof"] and row["asof"]<=data["generated_utc"][:10],"invalid price date")
            need(index[row["source"]]["status"] in ("ok","partial"),"unconfirmed price")
            evidence=row.get("price_source") or row["source"]
            need(evidence in index and index[evidence]["status"] in ("ok","partial"),"secondary source unconfirmed")
            if evidence=="sec_ftd":
                need(kind=="reference" and not row.get("prior") and row.get("volume") is None,"SEC reference misclassified")
        else:
            need(row["why"],"unpriced without reason")
        if row.get("prior") is not None:
            need(price and kind in {"delayed","close"} and row.get("prior_asof") and
                 date.fromisoformat(row["prior_asof"])<date.fromisoformat(row["asof"]),"invalid comparison")
        group="unpriced" if price is None else "market" if kind in {"close","delayed"} else "other"
        need(row["group"]==group,"misclassified record")
        tally[group]+=1
    tally["total"]=len(rows)
    for k in ("total","market","other","unpriced"):
        need(k in page.ids,"missing counter "+k)
        need("".join(page.ids[k][-1]).strip()==format(tally[k],","),"counter mismatch "+k)
    labels(page)
    return page,tally


def revenue(render):
    return sales["run"](render,check,tests)


def file_report(path):
    """Read page assets as ordinary text and compare them with the reviewed source."""
    html=path.read_text(encoding="utf-8")
    page,tally=check(html)
    for fname,asset in (("world.js",page.js),("world.css",page.css)):
        need(asset==(HERE.parent/fname).read_text(encoding="utf-8").strip(),"unexpected asset "+fname)
    if page.snapshot["mode"]=="observed":
        need(page.top==guard["TOP"],"missing quick links")
        links(html)
        run_path(str(HERE/"receipts.py"))["reconcile"](page)
    return page.snapshot["mode"],dict(tally)


def links(html):
    """Mutate navigation in isolation. Keep all controls and both asset digests intact."""
    body,tail=html.split('<script id="snapshot" type="application/json">',1)
    minimal=body+'<script id="snapshot" type="application/json">{}</script>'+tail.split('</script>',1)[1]
    Page(minimal)
    broken=[]
    for name in sorted(guard["TOP"]):
        symbol=f'<a href="{name}">{guard["RELATED"][name]}</a>'
        start,middle,end=minimal.split(symbol)
        broken.extend([start+symbol*2+middle+symbol+end,start+symbol+middle+symbol*2+end,
                       start+middle+symbol+end,start+symbol+middle+end,
                       minimal.replace("</main>",symbol+"</main>",1),
                       minimal.replace(symbol,symbol.replace(name,"../"+name),1),
                       minimal.replace(symbol,symbol.replace(name,"//example.invalid/"+name),1),
                       minimal.replace(symbol,symbol.replace(guard["RELATED"][name],"Other"),1)])
    broken.extend([minimal.replace("</nav>",'<a href="Lab.html">$8 lab</a></nav>',1),
                   minimal.replace("</nav>",'<a href="#sources">Duplicate</a></nav>',1)])
    for i,case in enumerate(broken):
        try:
            Page(case)
        except ValueError:
            continue
        raise ValueError(f"accepted altered navigation {i}")
    return len(broken)


def secondary(render):
    credit=tests["attached"]()
    page,tally=check(render(credit))
    need(tally==dict(total=4,market=1,other=1,unpriced=2),"linked estimates counted as new listings")
    need(page.snapshot["rows"][0]["price_source"]=="sec_ftd","price provenance lost")
    need(credit["sources"][-1]["terms"] in "".join(page.text),"escaped attribution lost")
    need("r.price_source===source" in page.js and "price_source" in page.js,"missing reference filter")
    for phrase in ("RADA","AXU","Trading status unconfirmed","Estimated session","Shares / units traded",
                   "records linked to existing listings","historical(r)&&unconfirmed(r)",
                   "Value per share or unit","Current trading status is unconfirmed","TWD inferred"):
        need(phrase in page.js,"missing distinction "+phrase)
    volume=deepcopy(credit)
    for row in volume["rows"]:
        row["volume"]=123
    volume_rows=check(render(volume))[0].snapshot["rows"]
    need([r["volume"] for r in volume_rows]==[None,None,None,"123"],"unsupported volume")
    changes=[("price_source","noreceipt"),("country","IL"),("currency","ILS"),("price_kind","close"),("price_source",tests["BREAKOUT"])]
    for field,value in changes:
        invalid=deepcopy(credit)
        invalid["rows"][0][field]=value
        try:
            output=render(invalid)
        except ValueError:
            continue
        item=check(output)[0].snapshot["rows"][0]
        need(item["price"] is None and item["group"]=="unpriced","bad reference "+field)


def run(render):
    valid=tests["example"]()
    clean=deepcopy(valid)
    html=render(clean)
    need(clean==valid,"modified original")
    initial,tally=check(html)
    need(tally==dict(total=6,market=2,other=2,unpriced=2),"unpriced or cross-listing lost")
    need(initial.snapshot["mode"]=="synthetic","fixtures classified as observations")
    need("Synthetic preview" in html and "No market observations" in html,"unlabeled simulation")
    rows=initial.snapshot["rows"]
    need(rows[0]["volume"]=="0" and rows[1]["volume"] is None,"missing volume interpreted as zero")
    need(rows[2]["price"]=="0.048" and rows[2]["currency"]=="ILS","altered major units")
    need([r["symbol"] for r in rows[:3]]==["DLTA","DLTA.B","DLTA"],"class or cross-listing lost")
    need(not any(r["conflict"] for r in rows),"cross-listing treated as a conflict")
    duplicates=deepcopy(valid)
    duplicates["rows"].extend([dict(valid["rows"][0],price="12.5000"),dict(valid["rows"][0],price="12.5001")])
    duplicates["sources"][0]["rows"]=4
    rivals,_=check(render(duplicates))
    need([i for i,r in enumerate(rivals.snapshot["rows"]) if r["conflict"]]==[0,6,7],"undisclosed price conflict")
    duplicates["rows"].pop()
    duplicates["sources"][0]["rows"]=3
    equals,_=check(render(duplicates))
    need(not any(r["conflict"] for r in equals.snapshot["rows"]),"padding treated as a conflict")
    blank,counts=check(render(tests["unavailable"]()))
    need(counts["total"]==0 and blank.snapshot["sources"][0]["status"]=="unavailable","invented coverage")
    secondary(render)
    results=Counter()
    results["invalid_revenue_suppressed"]=revenue(render)
    results["blocked_link_changes"]=links(render(dict(valid,related=["Holdings.html","Participation.html"])))
    for name,item in tests["must_refuse"]():
        try:
            render(item)
        except ValueError:
            results["blocked_fixture"]+=1
        else:
            raise ValueError("fixture accepted as observation "+name)
    for kind,name,item in tests["mutations"](valid):
        try:
            result=render(item)
        except (ValueError,TypeError):
            results["refused"]+=1
            continue
        page,_=check(result)
        need(page.js==initial.js and page.css==initial.css and page.tags==initial.tags,"dynamic markup "+name)
        first=page.snapshot["rows"][0]
        if name.startswith(("price-","invalid-","conflict-price_kind-0","conflict-currency","conflict-source","conflict-asof")):
            need(first["price"] is None and first["group"]=="unpriced","unsupported price "+name)
        if name in ("conflict-price_kind-6","conflict-price_kind-7"):
            need(first["price"]=="12.50" and first["group"]=="other","valuation lost "+name)
        if name.startswith(("prior-","conflict-prior","conflict-price_kind")):
            need(first["prior"] is None and first["prior_asof"] is None,"unsafe comparison "+name)
        results["inert"]+=1
    for marker,fragment in [("</body>",'<a href="//example.invalid">External</a>'),("</body>",'<base href="../">'),
            ("</body>",'<script></script>'),("</body>",'<img src="pixel.png">'),("</body>",'<input onclick="action()">'),
            ("</body>",'<meta http-equiv="refresh">'),("</style>",'body{color:red}'),("</script>",'broken data')]:
        try:
            check(html.replace(marker,fragment+marker,1))
        except ValueError:
            results["blocked_markup"]+=1
        else:
            raise ValueError("accepted page mutation")
    return dict(results)


if __name__=="__main__":
    import sys
    if len(sys.argv)!=2:
        raise SystemExit("Pass a dashboard HTML path, or call run(render) with the renderer.")
    print("PASS",file_report(Path(sys.argv[1])))
