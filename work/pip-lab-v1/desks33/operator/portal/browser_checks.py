"""Offline acceptance tests for the actual, self-contained market desk."""
from __future__ import annotations

from pathlib import Path
import hashlib
import json
import re
import runpy
import sys
import time
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ROOT = HERE.parents[4]
RELEASE = ROOT / "outputs" / "Pip-Desk"
OFFLINE = runpy.run_path(str(LAB / "news33" / "visual" / "browser.py"))["offline"]
TABS = ["overview", "stocks", "news", "crypto", "property", "income", "lab", "teams"]
WIDTHS = [320, 390, 501, 700, 768, 920, 921, 1024, 1280, 1440]
WAIT = "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))"
BAD = re.compile(r'\b(undefined|null|NaN|Infinity|Invalid Date)\b|\[object Object\]|\$\{')

def audit(folder: Path, require_notes=True):
    assert sys.version_info[:2] == (3, 12) and not sys.flags.optimize
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert folder.resolve() == folder and folder in (HERE / "draft", RELEASE)
    page = folder / "Pip.html"
    raw = page.read_bytes()
    assert raw == runpy.run_path(str(HERE / "build.py"))["pages"]()["Pip.html"]
    notes = {"/desks33/operator/Review.md"}
    stats = {"page": hashlib.sha256(raw).hexdigest(), "views": 0, "layouts": 0, "stocks": 0,
             "stock_rules": 0, "stories": 0, "examples": 0, "renderChecks": 0}
    hrefs = set()

    with OFFLINE() as br:
        br.allowed.add(page.as_uri())
        ev = br.evaluate
        br.viewport(1366)
        br.call("Page.navigate", url=page.as_uri())
        for _ in range(125):
            if ev("document.readyState==='complete'&&!!document.querySelector('#trend svg')"):
                break
            time.sleep(.04)
        else:
            raise RuntimeError("Page failed to open")
        assert ev("navigator.onLine===false")
        assert ev("Array.from(document.querySelectorAll('[data-tab]')).map(e=>e.dataset.tab)") == TABS
        assert not ev("document.querySelector('form,iframe,img,object,script[src],video,audio')!==null")

        def click(selector):
            ev("document.querySelector(" + json.dumps(selector) + ").click()")
        def control(k, v):
            click('[data-control="'+k+'"][data-option="'+v+'"]')
            assert ev('document.querySelector(' + json.dumps('[data-control="'+k+'"][aria-pressed=true]') + ').dataset.option') == v
        def fill(s, v, kind="input"):
            ev("(()=>{let e=document.querySelector("+json.dumps(s)+");e.value="+json.dumps(v)+
               ";e.dispatchEvent(new Event("+json.dumps(kind)+",{bubbles:true}))})()")
        def select(s, v):
            fill('[data-select="'+s+'"]', v, "change")
        def shown(s):
            return ev("document.querySelector("+json.dumps(s)+").innerText")
        def count(s):
            return ev("document.querySelectorAll("+json.dumps(s)+").length")
        def usable(tag):
            assert ev("document.querySelectorAll('h1').length===1 && !document.querySelector('#screen').hidden"), tag
            err = BAD.search(shown("body"))
            assert not err, (tag, err[0] if err else "")
            assert ev("document.documentElement.scrollWidth<=innerWidth"), ("overflow", tag, ev("document.documentElement.scrollWidth"))
            assert not br.problems(), (tag,br.problems()[:1])
            stats["renderChecks"] += 1
        def links():
            hrefs.update(ev("Array.from(document.querySelectorAll('a')).map(el=>el.getAttribute('href'))"))
        def tab(k):
            if "/" in k:
                ev("location.hash=" + json.dumps(k))
            else:
                click('[data-tab="'+k+'"]')
            for _ in range(80):
                if ev('document.querySelector("nav a[aria-current=page]")?.dataset.tab') == k.split("/")[0]:
                    break
                time.sleep(.03)
            else:
                raise AssertionError(k)
            ev(WAIT)
            assert ev('location.hash') == "#"+k
            stats["views"] += 1
        def chart(w):
            ticks = ev("""[...document.querySelectorAll('#trend text')].filter(t=>!t.textContent.startsWith('$')).map(t=>{
            const r=t.getBoundingClientRect();return [t.textContent,r.left,r.right]}).sort((a,b)=>a[1]-b[1])""")
            names = [t[0] for t in ticks]
            assert len(names)>=2 and len(set(names))==len(names), (w,names)
            assert names[-1].startswith("Jun") and names[0] in ("2020","2024")
            assert all(y[1]>=x[2]+2 for x,y in zip(ticks,ticks[1:])), (w,ticks)
            assert count("#trend path.graphline")==2
        for w in WIDTHS:
            br.viewport(w)
            for k in TABS+["stocks/costs","stocks/after","property/solar"]:
                tab(k)
                usable((k,w))
                links()
                assert ev("""[...document.querySelectorAll('[data-tab]')].every(e=>{
                let r=e.getBoundingClientRect();return r.width>20&&r.height>=30&&r.left>=0&&r.right<=innerWidth+0.1
                })"""), ("tab bar",w)
                assert ev("Array.from(document.querySelectorAll('progress')).every(p=>p.max>0&&p.value<=p.max&&p.getAttribute('aria-label'))")
                assert ev("""Array.from(document.querySelectorAll('input,select')).every(e=>e.labels?.length||e.getAttribute('aria-label'))""")
                if k in ("lab", "overview"):
                    chart(w)
                if k == "news":
                    assert count(".story")==24
                if k == "stocks":
                    assert count("#watch [data-stock]")==20
                stats["layouts"] += 1

        br.viewport(1280)
        tab("stocks")
        keys = ev("[...document.querySelectorAll('[data-stock]')].map(e=>e.dataset.stock)")
        assert len(keys)==len(set(keys))==20
        for key in keys:
            click('[data-stock="'+key+'"]')
            links()
            usable(key)
            assert count("#detail .checkset article")==12
            assert key[3:] in shown("#detail h2")
            assert ev("document.querySelector('#watch [aria-pressed=true]').dataset.stock")==key
            stats["stocks"]+=1
            stats["stock_rules"]+=12
        select("stockArea","IL")
        assert count("[data-stock]")==3 and "XTAE" in shown("#detail")
        select("stockArea","US")
        assert count("[data-stock]")==17
        select("stage","risk_hold")
        assert count("[data-stock]")==4
        fill("#stock-search","does not exist yet")
        assert count("[data-stock]")==0 and "No match" in shown("#detail")
        click("button[data-reset=stocks]")
        fill("#stock-search","TEVA")
        assert count("[data-stock]")==2
        select("stockArea","US")
        assert "NYSE" in shown("#detail h2") and "Hold" in shown("#detail")
        select("stockArea","IL")
        assert "XTAE" in shown("#detail h2") and "Background" in shown("#detail")
        tab("stocks/IL/LUMI")
        assert "77,200" in shown("#detail")
        click('#detail a[href="#news/IL/LUMI"]')
        ev(WAIT)
        assert count(".story")==2 and "77,200" in shown("#articles")
        tab("news/US/AMD")
        assert count(".story")==2 and "Published" in shown("#articles")
        click("button[data-reset=news]")
        assert count(".story")==24
        stats["stories"]=24
        assert count("#articles .source a")==24 and count("#articles .footnav a")==26
        assert ev("""[...document.querySelectorAll('a[href^=https]')].every(a=>a.relList.contains('noopener')&&a.relList.contains('noreferrer'))""")
        select("newsKind","halt")
        assert count(".story")==2 and "Current status unknown" in shown("#articles")
        select("newsKind","all")
        select("newsScope","macro")
        assert count(".story")==2
        click("button[data-reset=news]")
        fill("#news-search","<img src=x onerror=alert(1)>")
        assert count(".story")==0 and count("img")==0
        click("button[data-reset=news]")

        tab("stocks/after")
        assert "31 Dec 2026" in shown("#screen") and "1 Jan 2027" in shown("#screen") and "4 Jan 2027" in shown("#screen")
        assert count('#screen article a[href^="#stocks/US/"], #screen article a[href^="#stocks/IL/"]')==20
        click('a[href="#stocks/US/GOOG"]')
        ev(WAIT)
        assert "GOOG " in shown("#detail h2") and "Hold" in shown("#detail")
        tab("stocks/costs")
        assert "$7.90" in shown("#tickets") and "$11.75" in shown("#tickets") and "\u2212$0.05" in shown("#tickets")
        assert "No purchase" in shown("#tickets") and "$101.27" in shown("#tickets")
        control("ticket","40000")
        assert "+$199.52" in shown("#tickets") and "\u2212$1.24" in shown("#tickets")
        fill("#move","15")
        assert "+$18.62" in shown("#tickets")
        for bill in ("8","15.85","40000"):
            control("ticket",bill)
            for change in [-100,-50,0,14,15,28,100]:
                fill("#move",str(change))
                assert f"{change/20:.2f}%" in shown("#move-value")
                usable(("price",bill,change))
                stats["examples"]+=1
        click('[data-reset="move"]')
        control("ticket","15.85")
        assert "+$0.01" in shown("#tickets") and "+5.60%" in shown("#tickets")
        ev("document.querySelector('#move').focus()")
        br.key("ArrowLeft",37)
        assert "+0.65%" in shown("#move-value")
        tab("property/solar")
        assert "$4,948.44" in shown("#screen") and "$3,608.95" in shown("#screen")
        for power in ["30","75"]:
            control("selfuse",power)
            for financing in ("cash","loan"):
                control("funding",financing)
                for lease in ("regular","default","half"):
                    control("lease",lease)
                    usable((power,financing,lease))
                    stats["examples"]+=1
        assert "month 64" in shown("#screen")
        control("lease","default")
        assert ev("""[...document.querySelectorAll('tr')].some(r=>r.innerText.includes('Earned rent still due')&&r.innerText.includes('\\u20aa0.00'))""")
        control("lease","regular")
        tab("crypto")
        assert count('progress[max="5073"]')==12
        assert "5,073" in shown("#screen")
        control("cryptoWindow","probe")
        assert count('progress[max="36"]')==12
        links()
        control("cryptoWindow","archive")
        usable("crypto toggles")
        tab("property")
        assert "\u20aa732" in shown("#screen") and "1,433.46" in shown("#screen")
        control("vacancy","2")
        assert "\u2212\u20aa768" in shown("#screen")
        control("trust","capital")
        assert "\u2212$476.54" in shown("#screen")
        control("trust","base")
        assert "+$709.11" in shown("#screen")
        for family,options in (("vacancy",["0","1","2","stress"]),("trust",["base","capital","stress","withheld"])):
            for opt in options:
                control(family,opt)
                usable((family,opt))
                stats["examples"] += 1
        tab("income")
        for family,n in (("rights",3),("reserves",3),("routes",2),("all",8)):
            control("income",family)
            assert count("article.stack")==n, (family,count("article.stack"))
            links()
            usable(family)
        assert "$211.68" in shown("#screen")
        assert "$16,670" in shown("#screen")
        tab("lab")
        assert "$88,000.00" in shown("#goalNumbers")
        fill("#principal","8")
        fill("#target","1.33")
        assert "$23.96" in shown("#goalNumbers")
        for window,fee,end,delta in (("Long","Base","193,991.49","+1,015.57"),
                         ("Long","Stress","178,025.02","-12,816.21"),("Late","Base","64,902.46","-804.71"),
                         ("Late","Stress","62,722.52","-2,596.86")):
            control("window",window)
            control("fees",fee)
            assert end in shown(".balance") and delta[1:] in shown(".balance"), (fee,window,shown(".balance"))
            assert "$23.96" in shown("#goalNumbers")
            assert ("352,000" if window=="Long" else "160,000") in shown("#screen")
            chart(1280)
            ev("document.querySelector('#trend').focus()")
            br.key("Home",36)
            assert "Start" in shown("#chartread")
            br.key("ArrowRight",39)
            assert ("2020-01" if window=="Long" else "2024-01") in shown("#chartread")
            br.key("End",35)
            assert "2026-06" in shown("#chartread") and end in shown("#chartread")
            usable((window,fee))
            stats["examples"] += 1
        for trial,difference in (("standard","7,341.39"),("lower","7,094.90"),("stress","8,441.73")):
            control("trial",trial)
            assert "\u2212$"+difference in shown("#screen") and "41,203.96" in shown("#screen")
            stats["examples"] += 1
        fill("#principal","0")
        assert "positive" in shown("#goalNumbers")
        fill("#principal","8")
        tab("teams")
        tab("lab")
        assert "$23.96" in shown("#goalNumbers")
        tab("news")
        fill("#news-search","GOOGL")
        assert count(".story")==1
        tab("news/IL/LUMI")
        assert count(".story")==2
        ev("history.back()")
        for _ in range(20):
            ev(WAIT)
            if ev("location.hash")== "#news": break
        assert ev("location.hash")=="#news"
        assert ev("document.querySelector('#news-search').value")=="GOOGL"
        assert count(".story")==1 and "Alphabet" in shown("#articles")
        assert ev("!!window.navigation?.currentEntry?.key?!history.state:!!window.history.state?.pipVisit")
        ev("history.forward()")
        for _ in range(20):
            ev(WAIT)
            if ev("location.hash")=="#news/IL/LUMI": break
        assert "77,200" in shown("#articles") and count(".story")==2
        tab("stocks")
        click('[data-stock="US-AMD"]')
        tab("stocks/IL/LUMI")
        ev("history.back()")
        for _ in range(20):
            ev(WAIT)
            if ev("location.hash")=="#stocks":break
        assert "AMD" in shown("#detail h2")
        ev("history.forward()")
        for _ in range(20):
            ev(WAIT)
            if ev("location.hash")=="#stocks/IL/LUMI":break
        assert "77,200" in shown("#detail")
        top=ev("location.hash")
        ev("document.querySelector('.skip').focus()")
        br.key("Enter",13)
        ev(WAIT)
        assert ev("location.hash")==top and ev("document.activeElement.id")== "main"
        tab("news")
        ev("history.back()")
        for _ in range(20):
            ev(WAIT)
            if ev("location.hash")==top:break
        assert ev("location.hash")==top and "77,200" in shown("#detail")
        tab("stocks/costs")
        tab("overview")
        click('a[href="#stocks/IL/LUMI"]')
        ev(WAIT)
        assert "77,200" in shown("#detail") and count("#detail .checkset article")==12
        br.check()

    assert all(hrefs)
    local = 0
    for href in sorted(hrefs):
        u=urlsplit(href)
        if u.scheme:
            assert u.scheme=="https" and u.netloc and not u.username and not u.password
        elif u.path:
            path=(RELEASE/unquote(u.path)).resolve()
            assert path.is_relative_to(ROOT)
            local+=1
            if u.path in ("Stocks.html","Holdings.html","Participation.html"):
                assert (folder/u.path).is_file()
            elif require_notes or not any(u.path.endswith(s) for s in notes):
                assert path.is_file(),href
        else:
            assert u.fragment.split('/')[0] in TABS+["main"],href
    stats["links"] = len(hrefs)
    stats["localPaths"] = local
    stats["onlineCalls"] = 0
    return stats

if __name__=="__main__":
    assert sys.argv[1:] in ([],["draft"],["preview"])
    print(json.dumps(audit(HERE/"draft" if sys.argv[1:] else RELEASE, sys.argv[1:]!=["preview"]), sort_keys=True))
