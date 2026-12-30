"""Offline final audit for PIP-206. Read-only unless explicitly creating the first receipt."""
from html.parser import HTMLParser
from io import StringIO
from pathlib import Path
from urllib.parse import unquote, urlsplit
import csv
import json
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import source_clock as s
import precheck
import report
import viewer

HERE=s.HERE
LEAD="faf5e25d1f1f387dcd813352ee9f72134e2d6e6689b3085986caf6c08aa61e06"
LOCKS="0e5181c714ce0c3954d5ff0265eb5f9b93f9fda1630f5a70ac9ada1012597999"
RESULT="7a7cb49123a4b13e9c63b29694922aa540a44ef1eb2b766c9f6b85334f85c936"
DISPLAY="cc50ae0502b0ed7398c806c0451e6b62750ba9bb8c6a9f53ef0d450b4e87ea9d"
RECEIPT=HERE/"Receipt.json"
REVIEWS={
    "second_reader":("89446f16265f673d4b69af69eb9a61309c2a43465aa02fe46078b85cd128c80e",
                     "226c2e214d3963d249373cc637a002012502a4dbe1e9bfba4e2cbbf531411a4c"),
    "counterexample":("b10760d415041d4d2182651c35430af3fbd7c6de10607b42e9988cd1eb354a0c",
                      "d3d5416c94f8bcd85bed9322259199018e5d6ce473cf974695e09f9695b4afd4")
}


def read(path, expected=None):
    return json.loads(s.get(path,expected))


def group(folder, digests):
    for name,pin in digests.items():
        s.check(Path(name).name==name and len(pin)==64)
        s.get(folder/name,pin)


def replay():
    locks=read(HERE/"Locks.json",LOCKS)
    s.get(HERE/"Calendar.md",locks["calendar_note"])
    s.check(locks["lead"]==LEAD and s.get(HERE/"Freeze.json",LEAD)==report.sealed())
    s.check(not (HERE/"Failure.json").exists())
    clock,original=precheck.evidence()
    s.check(set(original)==set(report.ORIGINAL))
    for name,raw in original.items():
        s.check(s.get(HERE/name)==raw,"prior proof "+name)
    record=read(HERE/"Computed.json",RESULT)
    s.check((record["freeze"],record["locks"])==(LEAD,LOCKS))
    rebuilt=report.files(clock)
    s.check(len(rebuilt)==9 and set(record["files"])==set(rebuilt))
    for name,raw in rebuilt.items():
        s.check(s.get(HERE/name,record["files"][name])==raw,"replay mismatch "+name)
    return locks,record["files"]


def table(path):
    rows=csv.DictReader(StringIO(s.get(path).decode("utf-8-sig")))
    s.check(len(rows.fieldnames)==len(set(rows.fieldnames)))
    return list(rows)


def same_dates():
    """Check the descriptive size decomposition in the report from the signed transaction rows."""
    rows=[row for row in table(HERE/"Sales.csv") if row["rate"]=="standard"]
    split={case:[row for row in rows if row["case"]==case] for case in ("flat","moving")}
    keys=("decision","symbol","entry","sale","reason","ratio_hex")
    totals={k:dict(count=0,moving=0,flat=0) for k in ("above","equal","below")}
    for a,b in zip(split["moving"],split["flat"],strict=True):
        s.check(all(a[k]==b[k] for k in keys))
        principal=int(a["principal"])
        s.check(int(b["principal"])==3_100_000_000)
        row=totals["above" if principal>3_100_000_000 else "below" if principal<3_100_000_000 else "equal"]
        row["count"]+=1
        row["moving"]+=int(a["net"])
        row["flat"]+=int(b["net"])
    s.check(totals==dict(above=dict(count=55,moving=-517155753,flat=-387567248),
                         below=dict(count=56,moving=2071159664,flat=2108841200),
                         equal=dict(count=1,moving=-147890195,flat=-147890195)))
    for case in split:
        s.check(sum(r[case] for r in totals.values())==read(HERE/"Paths.json")[case+"|standard"]["full"]["net"])
    return totals


def reviews(locks,files):
    paths=read(HERE/"Paths.json")
    compare={name:files[name] for name in ("Accounts.csv","Monthly.csv","Paths.json")}
    counts=read(HERE/"Tests.json")["counts"]
    s.check(counts==dict(candidate_starts=112,funded_records=672,horizons=12,
                         months=96,original_role_months=192,paths=6))
    s.check(len(paths)==6 and len(table(HERE/"Sales.csv"))==672)
    for owner,(match_sha,review_sha) in REVIEWS.items():
        base=HERE/owner
        s.get(base/"Review.md",review_sha)
        frozen=read(base/"Freeze.json",locks[owner])
        match=read(base/"Match.json",match_sha)
        independent=read(base/"Independent.json",match["independent"])
        s.check(match["freeze"]==independent["freeze"]==locks[owner])
        s.check(compare==match["files"])
        if owner=="second_reader":
            method=frozen["method"]
            s.check((method["earlier"],method["contract"],method["lead_plan"])==
                    (s.HISTORY,s.SCHEMA,s.PLAN))
            group(base,method["sources"])
            s.get(base/"Calendar.json",frozen["calendar"])
            s.get(base/"Preflight.json",frozen["preflight"])
            bound={"paths":"Paths.json","checks":"Funding.json","details":"Details.json",
                   "release":"Release.json"}
            group(base,{name:independent[name_key] for name_key,name in bound.items()})
            s.check(independent["lead"]==LEAD and match["lead"]==RESULT)
            s.check(match["calendar"]==frozen["calendar"] and match["funding"]==independent["checks"])
            m=match["matched"]
            actual=m["paths"],m["sales"],m["Monthly.csv"],m["Accounts.csv"]
        else:
            s.check((frozen["lead"],frozen["contract"])==(s.PLAN,s.SCHEMA))
            s.get(base/"Prior.json",frozen["prior"])
            group(base,frozen["checker"])
            group(base,independent["files"])
            s.check(match["computed"]==RESULT)
            s.check(table(base/"Accounts.csv")==table(HERE/"Accounts.csv"))
            s.check(s.get(base/"Monthly.csv")==s.get(HERE/"Monthly.csv"))
            actual=match["matched"],match["trades"],match["month_rows"],match["account_rows"]
        s.check(actual==(6,672,96,12))
        s.check(s.json_bytes(read(base/"Paths.json"))==s.json_bytes(paths),owner+" account mismatch")
    return counts


class Targets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]

    def handle_starttag(self,tag,attrs):
        for key,value in attrs:
            if key in {"href","src","srcset","action","poster","data"}:
                s.check(tag=="a" and key=="href" and value,"unexpected linked resource")
                self.urls.append(value)


def local(doc,target):
    url=urlsplit(target)
    s.check(not url.netloc and not url.scheme and not url.query and url.path)
    path=(doc.parent/unquote(url.path)).resolve()
    s.check(path.is_relative_to(s.LAB) and (path==RECEIPT or path.is_file()
             or (path.parent==HERE and path.name in REVIEWS and path.is_dir())),target)


def display():
    result=read(HERE/"Display.json",DISPLAY)
    raw=s.get(HERE/"Balance.html",result["html"])
    s.check(raw==viewer.page() and result["errors"]==[])
    group(HERE,result["pdfs"])
    s.check(sorted(item["width"] for item in result["results"])==[320,390,560,744,790,944,1024,1366])
    s.check(all((r["cases"],r["months"],r["labels"],r["failed"])==(6,84,252,[])
                for r in result["results"]))
    s.check({r["id"]:r["pages"] for r in result["prints"]}==
            {h+"-"+cost:2 for h in s.PREFIX for cost in s.RATES})
    parser=Targets()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    s.check(len(set(parser.urls))==len(parser.urls)==6)
    for target in parser.urls:
        local(HERE/"Balance.html",target)
    n=len(parser.urls)
    for doc in HERE.rglob("*.md"):
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)",s.get(doc).decode("utf-8")):
            local(doc,target)
            n+=1
    return n


def verify():
    s.runtime()
    locks,files=replay()
    counts=reviews(locks,files)
    links=display()
    inventory={}
    for path in sorted(HERE.rglob("*")):
        s.check(path==path.resolve() and not path.is_symlink() and not path.is_junction())
        if path==RECEIPT or path.is_dir():
            continue
        inventory[path.relative_to(HERE).as_posix()]=s.digest(s.get(path))
    return s.json_bytes(dict(project="PIP-206",files=inventory,links=links,counts=counts,
                             standard_full_by_purchase_size_microdollars=same_dates(),
                             owners=LOCKS,prior=s.HISTORY,outputs=RESULT,display=DISPLAY))


if __name__=="__main__":
    s.check(sys.argv[1:] in ([],["seal"]))
    raw=verify()
    if sys.argv[1:]==["seal"]:
        s.save(RECEIPT.name,raw)
    s.check(s.get(RECEIPT)==raw,"receipt changed")
    doc=json.loads(raw)
    print("PIP-206 checked",len(doc["files"]),"files and",doc["links"],"links",s.digest(raw))
