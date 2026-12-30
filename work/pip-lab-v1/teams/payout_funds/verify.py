"""Read-only PIP-284 release checks. No network, accounts or broker access."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import csv
import json
import re
import shutil
import subprocess
import sys
from urllib.parse import unquote

root=Path(__file__).resolve().parent


def js(name):
    return json.loads((root/name).read_text(encoding="utf-8"))


def table(name):
    with (root/name).open("r",encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def hashes(files,archive=None):
    for name,value in files.items():
        path=root/name
        if archive is not None and (root/archive/name).is_file():
            path=root/archive/name
        assert digest(path)==value,(path,value)
    return len(files)


def proof():
    total=0
    for f,key in (("Summary.json","hashes"),("Stock.json","hashes"),("Challenge.json","hashes"),
                  ("Bounds.json","hashes"),("Robustness.json","input_sha256")):
        total+=hashes(js(f)[key])
    total+=hashes(js("initial/Summary.json")["hashes"],"initial")
    total+=hashes(js("supplement_initial/Robustness.json")["input_sha256"],"supplement_initial")
    reports=[
        ("Comparison.json","total","discrepancies","files"),
        ("StockComparison.json","total","mismatches","sha256"),
        ("RollingComparison.json","total","mismatches","sha256"),
        ("BoundComparison.json","count","discrepancies","compared_hashes"),
        ("R2Comparison.json","count","discrepancies","hashes")]
    fp=0
    for name,cnt,err,keys in reports:
        r=js("independent/"+name)
        assert not r[err],(name,r[err])
        total+=hashes(r[keys])
        fp+=r[cnt]
    assert digest(root/"Summary.json")==js("independent/Comparison.json")["summary_sha256"]
    assert digest(root/"initial/Summary.json")==js("independent/initial/Comparison.json")["summary_sha256"]
    print(total+2,"documented hash matches.",fp,"independent comparisons without discrepancy.")


def ledgers():
    counts={"Monthly.csv":760,"MonthlyGrowth.csv":426,"MonthlySales.csv":144,"Fiscal.csv":42,
            "StockSales.csv":504,"Starts.csv":242,"GainStress.csv":600,"BestMonth.csv":48,
            "ReturnDifferences.csv":48,"AlternativeYears.csv":26,"AlternativeTiming.csv":480,"AlternativeStarts.csv":66}
    for f,n in counts.items():
        assert len(table(f))==n,(f,len(table(f)))
    actual=table("Monthly.csv")
    primary=[x for x in actual if x["run"]=="calendar" and x["scenario"]=="base"]
    assert len(primary)==len({(x["ticker"],x["month"]) for x in primary})==64
    assert sum(int(x["events"]) for x in primary)==163
    assert sum(not x["mark"] for x in primary)==28
    assert all(D(x["draw"])<4000 and not D(x["carry"]) for x in actual if x["run"]=="calendar")
    paid=Counter()
    months=Counter()
    for r in actual:
        key=(r["run"],r["scenario"],r["ticker"])
        paid[key]+=D(r["draw"])
        months[key]+=1
        if r["mark"]:
            discrepancy=D(r["wealth_with_cash_held"])-D(r["net_after_capped_draws"])-paid[key]
            assert abs(discrepancy)<=(months[key]+2)*D(".005")
            assert abs(D(r["net_if_all_paid_spent"])+D(r["carry"])-D(r["net_after_capped_draws"]))<=D(".01")
        else:
            assert not r["wealth_with_cash_held"] and not r["net_after_capped_draws"]
    raw=table("cash/earlier.csv")
    assert len(raw)==12 and sum(D(r["amount"]) for r in raw)*1964==D("35837.3044")
    case=[r for r in actual if r["run"]=="match24" and r["ticker"]=="NVDY" and r["scenario"]=="base"][:12]
    assert sum(D(r["gross"])>=4000 for r in case)==4
    assert sum(D(r["draw"])>=4000 for r in case)==6
    assert sum(D(r["draw"])>=4000 and bool(r["mark"]) for r in case)==4
    assert [r["month"] for r in case if D(r["draw"])==4000 and not r["mark"]]==["2024-05","2024-08"]
    assert sum(x["rounding_overlaps"]=="False" for x in table("ReturnDifferences.csv"))==25
    r=js("Robustness.json")
    assert r["hindsight"]["favorable_union"]["checkpoints"]["16"]["whole_cent_limit"]==3310.99
    assert all(v["strict_pass"]==0 and v["terminal_pass"]==0 for v in r["overlapping_windows"])
    assert all(x["retained_wealth"]<40000 for k,x in js("Bounds.json")["march"].items() if k!="USD")
    print(sum(counts.values()),"derived ledger rows.",len(primary),"main cash observations, 28 explicitly unpriced.")


def links():
    all_links=0
    for file in list(root.rglob("*.md"))+[root/"Payouts.html"]:
        txt=file.read_text(encoding="utf-8")
        refs=re.findall(r'\]\(([^)]+)\)',txt) if file.suffix==".md" else re.findall(r'href="([^"]+)"',txt)
        for link in refs:
            if link.startswith(("https://","http://","#")):
                continue
            target=(file.parent/unquote(link.split("#")[0])).resolve()
            assert target.is_relative_to(root) and target.exists(), (file,link)
            all_links+=1
    notes=(root/"Sources.md").read_text(encoding="utf-8")
    for key in set(x["source"] for f in ("Marks.csv","AdditionalNav.csv") for x in table(f)):
        assert ("| "+key+" |") in notes or ("["+key+",") in notes,key
    print(all_links,"local links and all mark keys verified.")


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set()
        self.tally=Counter()
        self.fees=[]
        self.models=[]

    def handle_starttag(self,tag,attrs):
        props=dict(attrs)
        if "id" in props:
            assert props["id"] not in self.ids
            self.ids.add(props["id"])
        if tag in ("img","script","link"):
            assert "src" not in props and "href" not in props
        c=props.get("class","")
        self.tally[c]+=1
        if c=="cashcase":
            self.fees.append({"fee":props["data-fee"],"h":props["data-h"]})
        if c=="linecase":
            self.models.append({"fee":props["data-fee"],"model":props["data-model"]})


def html():
    doc=(root/"Payouts.html").read_text(encoding="utf-8")
    p=Structure()
    p.feed(doc)
    assert {"period","cost","month","model","when","fee"}<=p.ids
    assert p.tally["linecase"]==p.tally["cashcase"]==6
    assert p.tally["readout"]==144 and p.tally["fund"]==24
    assert all(s in doc for s in ("$26,423.24","$9,060.32","$29,210.97","$29,120.42","$53,377.09","$12,670.51"))
    assert "{{" not in doc
    node=shutil.which("node")
    if not node:
        print("Static HTML check passed. Optional control test requires Node.")
        return
    inline=doc.split("<script>")[1].split("</script>")[0]
    assert inline==(root/"View.template.html").read_text(encoding="utf-8").split("<script>")[1].split("</script>")[0]
    # Check state transitions with a tiny local DOM fixture. No browser or network.
    before="""
    const select=value=>({value,options:[{text:'charge'}],selectedIndex:0,addEventListener(){}})
    const ids={period:select("12"),cost:select("base"),model:select("chart_then_nport"),month:select("12"),when:{},fee:{}}
    const cashViews=CASH.map(dataset=>({dataset}))
    const lineViews=LINES.map(dataset=>({
      dataset,guide:{setAttribute(k,x){this[k]=x}},
      labels:Array.from({length:24},(_,i)=>({dataset:{n:String(i+1)}})),
      querySelector(k){return this.guide},
      querySelectorAll(k){return k==='.readout'?this.labels:[]}
    }))
    const document={getElementById:k=>ids[k],querySelectorAll:k=>k==='.cashcase'?cashViews:lineViews}
    """.replace("CASH",json.dumps(p.fees)).replace("LINES",json.dumps(p.models))
    after="""
    let runs=0
    for (const c of cashViews) for (const m of lineViews) if (c.dataset.fee===m.dataset.fee) for(let i=1;i<=24;i++) {
      cost.value=c.dataset.fee
      period.value=c.dataset.h
      month.value=String(i)
      model.value=m.dataset.model
      update()
      if(c.hidden || m.hidden || cashViews.filter(x=>!x.hidden).length!==1 || lineViews.filter(x=>!x.hidden).length!==1)throw Error('view')
      if(m.labels[i-1].hidden || m.labels.filter(x=>!x.hidden).length!==1 || m.guide.x1!==65+34*i)throw Error('month')
      runs++
    }
    if(runs!==288) throw Error('incomplete control fixture')
    console.log(runs,'report control combinations checked in Node.')
    """
    subprocess.run([node,"-"],input=(before+inline+after).encode(),check=True,timeout=12)


if __name__=="__main__":
    assert __debug__,"Run without optimization flags."
    print("Python",sys.version.split()[0])
    proof()
    ledgers()
    links()
    html()
    manifest=root/"Evidence.sha256"
    if manifest.exists():
        entries={name:h for h,name in (s.split("  ",1) for s in manifest.read_text(encoding="utf-8").splitlines())}
        print(hashes(entries),"release file digests checked.")
