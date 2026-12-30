"""Verify the closed evidence without opening any external price archive."""
import csv
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HERE, LAB, START, HOUR, file, encoded, runtime, require, save, sha, timestamp
from dates import COMPUTED, AGREEMENT, MATCH, load, by_case
from reader import DATES, render


class Display(HTMLParser):
    def __init__(self):
        super().__init__()
        self.references = []
        self.ids = set()
        self.targets = []
    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if "id" in props:
            require(props["id"] not in self.ids)
            self.ids.add(props["id"])
        if "aria-controls" in props:
            self.targets.append(props["aria-controls"])
        if "href" in props:
            self.references.append(props["href"])
        require("src" not in props and tag not in {"iframe","form","object"})


def verify():
    data = load()
    dates = json.loads(file(HERE/"Dates.json",DATES))
    for name, proof in dates["files"].items():
        file(HERE/name,proof)
    file(HERE/"dates.py",dates["method"])
    file(HERE/"Readback.md",dates["definitions"])
    require([dates[x] for x in ("computed","reader","critic")]==[COMPUTED,MATCH,AGREEMENT])
    require(data["Reader"]["effects"]["tests"]==data["Tests"])
    require(data["Reader"]["sources"]==data["Calendars"]["checks"])
    require(data["Reader"]["effects"]["unresolved_terms"]==3)
    require(not data["Tests"]["passed"])
    for name, expected in (("second_reader/Reconstruction.json",data["Reader"]["independent"]),
                           ("second_reader/verify.py",data["Reader"]["check"]),
                           ("counterexample/Clock.json",data["Critic"]["clock"]),
                           ("counterexample/Fixtures.json",data["Critic"]["fixtures"]),
                           ("counterexample/Availability.json",data["Critic"]["availability"]),
                           ("counterexample/CalendarCheck.json",data["Critic"]["grid"]),
                           ("counterexample/reconcile.py",data["Critic"]["method"])):
        file(HERE/name,expected)
    freeze = json.loads((HERE/"Freeze.json").read_bytes())
    for name,k in (("Plan.md","plan"),("portfolio.py","method"),("Coverage.md","coverage"),
                  ("Calendars.json","calendars"),("SourceLock.json","source_lock")):
        file(HERE/name,freeze[k])
    source = json.loads((HERE/"SourceLock.json").read_bytes())
    file(HERE/"archive.py",source["method"])
    evidence = list(csv.DictReader((HERE/"Choices.csv").read_text(encoding="utf8").splitlines()))
    require(len(evidence)==24 and len({(r["group"],r["month"]) for r in evidence})==24)
    require(sum(bool(r["roles_excluded"]) for r in evidence)==5)
    require(sum(int(r["prior_canceled"]) for r in evidence)==2)
    require(sum(bool(int(r["role"])) for r in evidence)==16)
    for r in evidence:
        g,p,m = r["group"],r["phase"],r["month"]
        candidates = {i:int(r[f"prior_net_{i:02}"]) for i in range(1,13) if r[f"prior_net_{i:02}"]}
        available = [i for i,v in candidates.items() if v>0]
        winner = min(available,key=lambda rid:(-candidates[rid],rid),default=0)
        require(int(r["role"])==winner==data["Choices"][g+"/"+p][m])
        require(int(r["roles_eligible"])==len(candidates))
        require(int(r["idle"])+int(r["busy"])+int(r["purchases"])==int(r["reviews"]))
        require(int(r["net"])==int(r["gross"])-int(r["costs"])==
                int(r["brought_forward_net"])+int(r["new_entries_sold_net"]))
        account, = by_case(data["Accounts"],g,p)
        row, = [a for a in account["months"] if a["month"]==m]
        for k in ("net","sales","purchases","exposed_hours","ending_settled","opening_settled"):
            require(row[k]==int(r[k]))
    require(len(data["Accounts"])==72)
    for a in data["Accounts"]:
        require(len(a["months"])==6)
        require(a["booked"]==a["gross"]-a["fees"]==sum(m["known_net"] for m in a["months"]))
        if a["complete"]:
            require(a["final"]==START+a["booked"]==a["available"]==START+a["closed_credits"]-a["paid"])
        else:
            require(a["net"] is None and a["final"] is None)
        if a["policy"]=="Monthly" and a["phase"]=="later":
            require(a["sales"]==a["scheduled"]==25)
    checks = json.loads((HERE/"Display.json").read_bytes())
    require(checks["errors"]==[] and checks["results"][0]["print_pages"]==4)
    require(len(checks["results"])==6 and all(x["months"]==24 for x in checks["results"]))
    html = file(HERE/"Growth.html",checks["file"])
    require(html==render())
    page = Display()
    page.feed(html.decode())
    require(set(page.targets).issubset(page.ids) and len(page.targets)==28)
    links=0
    def check(base,ref):
        path = (base/unquote(ref.split("#")[0])).resolve()
        require(path.is_relative_to(LAB) and (path.exists() or path==HERE/"Receipt.json"),ref)
    for ref in page.references:
        check(HERE,ref)
        links += 1
    files = {}
    for path in sorted(HERE.rglob("*")):
        require(path.resolve()==path and path.is_relative_to(HERE))
        if not path.is_file() or path==HERE/"Receipt.json":
            continue
        require(path.suffix in (".csv",".json",".py",".cjs",".md",".css",".js",".html",".txt"))
        if path.suffix==".md":
            for ref in re.findall(r"\[[^\]]*\]\(([^)]*)\)",path.read_text(encoding="utf8")):
                check(path.parent,ref)
                links += 1
        files[path.relative_to(HERE).as_posix()] = sha(path.read_bytes())
    return encoded(dict(experiment="PIP-195",passed=False,computed=COMPUTED,dates=DATES,
        reader=MATCH,critic=AGREEMENT,links=links,display=checks["file"],files=files))


if __name__=="__main__":
    runtime()
    require(sys.argv[1:] in ([],["seal"]))
    outcome = verify()
    if sys.argv[1:]==["seal"]:
        save("Receipt.json",outcome)
    require((HERE/"Receipt.json").read_bytes()==outcome)
    print("PIP-195 verified",sha(outcome),len(json.loads(outcome)["files"]),"files",
          json.loads(outcome)["links"],"links")
