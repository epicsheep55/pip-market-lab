"""Evidence audit and repeatable replay for PIP-220."""
import csv
import io
import json
import pathlib
import hashlib
import sys
import subprocess
import re
from collections import Counter
from decimal import Decimal as D
from urllib.parse import unquote

ROOT=pathlib.Path(__file__).resolve().parent
INDEX=ROOT/"Release.json"
FIXED={
    "Seal.json":"95647b08d4e2bc62d391cd8b707219b43fa0d02b168f5f2b0143b047012464e7",
    "Recheck.json":"c24803059dcd933a31733fdb05af3ace6e8b80e68cacf9a6d5fbd661bcb7aa39",
    "Agreement.json":"c57a221e9fa4388a22ebfe9b4aee9f8c358ee06b20e5c494dd307bd611ff3ca7",
    "independent/FinalComparison.json":"7475717f8ca53db20ef418981d6a6f613185b447b202c1c217d7929424b1589b",
    "independent/Overlap.json":"1479ce5d0e279b83cca0af569a2b6244ccf5b9492421c26dea6e4da0f691bdf9",
    "independent/Review.md":"117770fbccc6353e0f1dc7d5a9795e09b7444156dcb8cb211b5365fe982a1e12",
    "Overlap.csv":"7fce69b8c93aee4be5ec92be4e5a42484313c39a85850413fee4c563698bf128",
    "Months.png":"3890474e5b7a99d0e7ebabc08c5ec1182cc9771201a1a94f5ccd3e9f8e362736",
    "../../venue_public/Manifest.json":"da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e",
}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def text(p):
    return (ROOT/p).read_text("utf8")


def obj(p):
    return json.loads(text(p))


def table(p):
    return list(csv.DictReader(io.StringIO(text(p))))


def money(val,sign=True):
    x=D(val)
    return ("−" if x<0 else "+" if sign and x>0 else "")+"$"+format(abs(x),",.2f")


def audit():
    checks=Counter()
    lead=obj("Seal.json")["files"]
    prices=obj("../../venue_public/Manifest.json")["files"]
    for f,d in list(FIXED.items())+list(lead.items())+[("../../venue_public/"+s,v)for s,v in prices.items()]:
        assert digest(ROOT/f)==d,f
        checks["dependencies"]+=1
    official=obj("Agreement.json")
    assert official["discrepancies"]==0
    assert obj("independent/FinalComparison.json")["differences_remaining"]==[]
    for p in ROOT.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",p.read_text("utf8")):
            assert "://" not in link
            f=(p.parent/unquote(link.split("#")[0])).resolve()
            assert f.is_relative_to(ROOT.parent.parent) and (f.exists() or f==INDEX),(p,link)
            checks["links"]+=1
    overlap=obj("independent/Overlap.json")["cohorts"]
    for r in table("Overlap.csv"):
        horizon=("year" if r["months"]=="12" else "all16")+"_"+r["bp"]
        cohort=("one" if r["slots"]=="1" else "three")+("_only" if r["group"]=="single_path" else "_shared")
        g=overlap[horizon][cohort]
        for left,right in (("buys","buys"),("completed","closed"),("sales","filled"),("gross","gross"),
                           ("fees","fee"),("cost","friction"),("net","net")):
            assert D(r[left])==D(g[right]),(left,g)
            checks["overlap_fields"]+=1
        assert D(r["price_and_ticks"])==D(g["adverse"])+D(g["tick"])
        checks["overlap_fields"]+=1
    report=text("README.md")
    actual=[line for line in report.splitlines() if line.startswith("|") and "$" in line]
    known={(r["slots"],r["bp"],r["rule"],r["period"]):r for r in table("ledger/Accounts.csv")}
    expected=[]
    def line(*a):
        expected.append("| "+" | ".join(a)+" |")
    for n in ("1","3"):
        for bp in ("10","40"):
            line("One" if n=="1" else "Up to three","Standard" if bp=="10" else "Stress",
                 *(money(known[n,bp,"patient",w]["net"]) for w in ("year","following","sixteen","partial")))
            assert known[n,bp,"patient","sixteen"]["goal_months"]=="0"
    names=iter(("Shared, sized on one position","Only in one-position path",
                "Shared, sized on three positions","Only in three-position path"))
    for row in table("Overlap.csv"):
        if row["bp"]=="10" and row["months"]=="16":
            line(next(names),row["buys"],money(row["gross"]),money(row["cost"],False),money(row["net"]))
    one=known["1","10","patient","year"]
    whole=known["1","10","patient","sixteen"]
    line("Original intrahour stop",money(one["original_net"]),money(whole["original_net"]),whole["original_over"])
    for row,method in (("Next opening, unrestricted sale","immediate"),("Next opening, capped sale","patient")):
        a=known["1","10",method,"year"]
        b=known["1","10",method,"sixteen"]
        line(row,money(a["net"]),money(b["net"]),b["over_cap"])
    assert actual==expected,(actual,expected)
    checks["rows"]=len(actual)
    fields=(one["average"],one["shortfall"],one["free"],one["marked"],one["unmatched_basis"],one["settled"],
            whole["settled"],whole["gross"],whole["charge"],D(whole["rounding"])+D(whole["adverse"]),whole["average"])
    for value in fields:
        assert money(value,False) in report,(value,money(value,False))
        checks["labels"]+=1
    for row in table("checked/Without.csv"):
        if row["months"]=="16" and row["slots"]=="1" and row["bp"]=="10" and row["rule"]=="patient":
            assert money(abs(D(row["net"])),False) in report
            checks["labels"]+=1
    example=[q for q in table("ledger/Positions.csv") if q["slots"]=="1" and q["bp"]=="10"
             and q["rule"]=="patient" and q["symbol"]=="ZEC" and q["due"]=="1777446000"]
    assert len(example)==1
    x=example[0]
    assert x["orders"]=="5" and x["delay"]=="4" and x["qty"] in report
    for v in ("debit","credit","net"):
        assert money(abs(D(x[v])),False) in report
        checks["labels"]+=1
    return dict(inputs=FIXED,counts=dict(checks),checked_events=official["all_events"],
                files={f.relative_to(ROOT).as_posix():digest(f) for f in sorted(ROOT.rglob("*"))
                       if f.is_file() and f!=INDEX},drawn_months=16,decisions=16448)


def execute(script,*params,independent=False):
    path=ROOT/("independent" if independent else "")/script
    extra=[]
    if independent:
        loader=("import sys,runpy,pathlib; p=pathlib.Path(sys.argv.pop(1)).resolve();"
                "sys.path.insert(0,str(p.parent));runpy.run_path(str(p),run_name='__main__')")
        extra=["-c",loader]
    proc=subprocess.run([sys.executable,"-B","-I","-S",*extra,str(path),*params],check=True,
                        cwd=ROOT,capture_output=True,timeout=300)
    print(path.relative_to(ROOT),"matched",flush=True)


def repeat():
    execute("study.py","check",FIXED["Seal.json"])
    execute("repair.py","check",FIXED["Recheck.json"])
    execute("replicate.py","verify",independent=True)
    for name in ("aftercheck.py","corrections.py","overlap.py"):
        execute(name,independent=True)
    for name in ("agreement.py","overlap.py"):
        execute(name,"check")


if __name__=="__main__":
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and __debug__ and sys.dont_write_bytecode
    assert sys.argv[1:] in (["save"],["check"],["replay"])
    result=audit()
    payload=(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=True)+"\n").encode("ascii")
    if sys.argv[1]=="save":
        with INDEX.open("xb") as output:output.write(payload)
    assert INDEX.read_bytes()==payload
    if sys.argv[1]=="replay":
        repeat()
        assert result==audit()
    print("verified",len(result["files"]),result["counts"],digest(INDEX))
