"""Check printed cash, counts, times, privacy, independent receipts and links."""
import re
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import HERE,sha,read,put
import compare_v2

def get(name):
    return read(HERE/name)
def dollars(n):
    if n is None:
        return "Unknown"
    return f"${n/1000000:.6f}"
def signed(n):
    return ("+" if n>=0 else "−")+dollars(abs(n))
def cells(line):
    return [s.strip().replace("**","") for s in line.split("|")[2:-1]]

def main():
    matches=get("Match.json")
    assert matches==compare_v2.compare()
    cross=get("verify/Comparison.json")
    assert not cross["errors"]
    for k,v in get("verify/ReviewReceipt.json")["hashes"].items():
        assert sha(HERE/"verify"/k)==v
    for k,v in cross["lead"].items():
        assert sha(HERE/k)==v
    events=[get(g+".json") for g in ("opening","late")]
    extra=get("Supplement.json")["results"]
    simple=[x["conditional"][0]["cases"][0] for x in events]
    advanced=[x["conditional"][1]["cases"][0] for x in events]
    report=(HERE/"README.md").read_text(encoding="utf-8")
    tables=[x for x in report.split("\n\n") if x.startswith("| ")]
    assert len(tables)==4
    headers,account,ledger,timeline=[[cells(line) for line in table.splitlines()[2:]] for table in tables]
    expected=[[],[],[],[],[],[],[],[]]
    for g,ev in zip(("opening","late"),events,strict=True):
        gate=ev["admission"]
        october,december=extra[g]["dated"]
        series=[gate["allowance"],gate["minimum_required"],gate["ticket_required"],
                october["attempts"][0]["reserve"],december["attempts"][0]["reserve"],
                gate["minimum_immediate_receipt"],matches["derived"][g]["reverse"][1]["best_net"],589000]
        for i,n in enumerate(series):
            expected[i].append(dollars(n))
    assert expected==headers
    expected=[["No buy"]*4]
    for i in (0,2,1,3):
        expected.append([dollars(ev["conditional"][i]["cases"][0][pol]["ledger"]["terminal"])
                         for ev in events for pol in ("clock","separate")])
    expected.append([dollars(8000000+x["separate"]["ledger"]["passive_sol"]) for x in simple for _ in range(2)])
    expected.append(["$8"]*4)
    assert account==expected
    expected=[[dollars(620000*3)]*2]
    for key in ("buy_fees","locked","paid","recovered","before_deposits","change"):
        formatter=signed if key in ("before_deposits","change") else dollars
        expected.append([formatter(x["separate"]["ledger"][key]) for x in simple])
    expected.append([signed(x["advantage"]["total_advantage"]) for x in simple])
    assert ledger==expected
    for i,c in enumerate(timeline):
        expected=[]
        for case in advanced:
            row=case["separate"]["rows"][i]
            expected += [f'{row["signal"]} → {row["due"]}',f'+{row["change"]/10000:.4f}¢']
        assert c==expected
    for case in advanced:
        keep=case["separate"]["ledger"]["change"]-max(x["change"] for x in case["separate"]["rows"])
        assert f"{keep/10000:.4f}¢" in report
    tie=advanced[0]["separate"]["ledger"]["terminal"]-advanced[0]["clock"]["ledger"]["cash"]
    assert dollars(tie) in report
    files={}
    links=0
    for path in HERE.rglob("*"):
        if not path.is_file() or path.name=="Handoff.json":
            continue
        assert path.suffix in (".json",".md",".py")
        files[path.relative_to(HERE).as_posix()]=sha(path)
        data=path.read_text(encoding="utf-8")
        if path.suffix==".md":
            for link in re.findall(r'\]\(([^)]+)\)',data):
                if link.startswith("https://"):
                    continue
                assert (path.parent/link).resolve().is_file(),(path.name,link)
                links+=1
        if path.suffix in (".md",".json"):
            assert not re.search(r'(?<![A-Za-z0-9])[1-9A-HJ-NP-Za-km-z]{32,44}(?![A-Za-z0-9])',data),path.name
    money_cells=sum(len(r) for t in (headers,account,ledger,timeline) for r in t)
    receipt=dict(links=links,table_cells=money_cells,files=files,contributors=["lead","verifier","critic"],
                 checks=matches["checks"],fresh_intervals=0,admitted=0,real_orders=0,qualified=False)
    print(links,money_cells,put("Handoff.json",receipt))

if __name__=="__main__":
    main()
