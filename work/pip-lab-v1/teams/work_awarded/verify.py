"""Read-only corroboration of saved sample, source observations and economics."""
import json, re, hashlib, zipfile
from pathlib import Path
from urllib.parse import unquote
from xml.etree.ElementTree import fromstring

base=Path(__file__).resolve().parent
def obj(name):
    return json.loads((base/name).read_text(encoding="utf-8"))
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

ind=obj("independent/Comparison.json")
assert ind["total"]==43583 and ind["discrepancies"]==0
for name,sha in ind["source_sha256"].items(): assert digest(base/name)==sha
assert digest(base/"RepairPlan.md")=="f38e6ebadb25601ac686227adb23009132f7eebabb5361021c1d6940e902c795"
all_cases=obj("Results.json")
assert len(all_cases)==182
assert [x["year_net"] for x in all_cases if x["both_ok"]]==[49340]
assert len(obj("Ledger.json"))==len(all_cases)
pages=obj("Reviews.json")["pages"]
records=[row for p in pages for row in p["records"]]
assert len(pages)==len({p["url"].split("/")[3] for p in pages})==7
assert all(len(p["records"])==min(p["visible_header_count"],5) for p in pages)
assert len(records)==22 and not any(x["canceled_label"] for x in records)
assert [x["id"] for x in records if x["classification"]=="dashboard"]==["D2","D3","E1","F2"]
marginal=obj("independent/Challenge.json")["only_order"][1]
assert marginal["ask_cents"]==9500 and marginal["buyer_cents"]==10373
assert [marginal["receipt_cents"]-500-1000*(5+i) for i in range(4)]==[1948,948,-52,-1052]
assert len(obj("SampleChecks.json")["tests"])==42
assert all(h["value"]==h["expected"] for h in obj("SampleChecks.json")["tests"])
file=base/"outputs/PIP-303/Weekly sales repair.xlsx"
with zipfile.ZipFile(file) as z:
    assert z.testzip() is None
    assert not any("externalLink" in f or "vba" in f.lower() for f in z.namelist())
    def xml(name):
        root=fromstring(z.read("xl/"+name+".xml"))
        for e in root.iter(): e.tag=e.tag.split("}")[-1]
        return root
    assert [e.get("name") for e in xml("workbook").findall(".//sheet")]==["Weekly sales","Events"]
    styles=xml("styles")
    fonts=list(styles.find("fonts"))
    formats=list(styles.find("cellXfs"))
    tabs=[]
    for i in [1,2]:
        sh=xml("worksheets/sheet"+str(i))
        assert sh.find("cols/col").get("width")=="2"
        assert sh.find("sheetViews/sheetView").get("showGridLines")=="0"
        for name in ["hyperlinks","printOptions","pageMargins","pageSetup"]:
            assert len(sh.findall(name))<=1
        for view in sh.findall("sheetViews/sheetView"): assert len(view.findall("pane"))<=1
        order=["sheetViews","sheetFormatPr","cols","sheetData","conditionalFormatting","dataValidations","hyperlinks","printOptions","pageMargins","pageSetup","drawing","tableParts"]
        points=[order.index(c.tag) for c in sh if c.tag in order]
        assert points==sorted(points)
        cells={c.get("r"):c for c in sh.findall(".//c")}
        for address,c in cells.items():
            assert c.get("t")!="e"
            if c.find("v") is None: continue
            style=formats[int(c.get("s"))]
            font=fonts[int(style.get("fontId"))]
            assert font.find("name").get("val")=="Helvetica Neue"
            assert float(font.find("sz").get("val"))==(14 if address=="B2" else 10)
            if c.find("f") is not None: assert "ISNUMBER" not in c.findtext("f")
        tabs.append({key:c.findtext("v") for key,c in cells.items()})
    assert xml("tables/table1").get("ref")=="B8:F23"
    assert sh.find("dataValidations/dataValidation").get("sqref")=="D9:D23"
    report,events=tabs
    daily=[0]*7
    ids=set()
    original=0
    for row in map(str,range(9,23)):
        event_id=int(events["B"+row])
        assert event_id not in ids
        ids.add(event_id)
        amount=int(events["E"+row])
        original+=amount
        day=int(events["C"+row])-int(report["B12"])
        assert 0<=day<=6
        daily[day]+=amount*{"Sale":1,"Refund":-1,"Pending":0}[events["D"+row]]
    assert [int(report["G"+str(n)]) for n in range(12,19)]==daily
    assert [int(report[k]) for k in ("B7","E7","F7")]==[original,sum(daily),original-sum(daily)]==[1624,1194,430]
    assert report["I7"]=="All match"
for p in list(base.glob("*.md"))+list((base/"independent").glob("*.md"))+list((base/"receipts").glob("*.md")):
    for ref in re.findall(r"\]\(([^)]+)\)",p.read_text(encoding="utf-8")):
        if ref.startswith(("https:","http:")):continue
        target=p.parent/unquote(ref.split("#")[0])
        assert target.exists(),(p,ref)
for p in [base/"receipts/Hashes.sha256", base/"independent/SHA256.txt",base/"Hashes.sha256"]:
    if not p.exists() and p==base/"Hashes.sha256": continue
    for row in p.read_text(encoding="utf-8").splitlines():
        sha,name=row.split("  ",1)
        assert digest(p.parent/name)==sha,(name,"checksum")
print("Verified 182 cases, 22 review rows, 42 sample checks, 14 independent events, XLSX metadata, evidence links and available checksums.")
