"""Bind local PIP-215 evidence and check document links."""
from pathlib import Path
import re
import sys
import json
from urllib.parse import unquote
sys.path.insert(0,str(Path(__file__).resolve().parent))

from record import HERE, LAB, check, read, pins, encode, require_version, output
from audit import audit


def release():
    docs = [p for p in HERE.glob("*.md")]
    targets = set()
    count = 0
    for p in docs:
        text = read(p).decode("utf-8")
        for rel in re.findall(r"\]\(([^)]+)\)", text):
            if rel.startswith(("https://","#")):
                continue
            target = (p.parent/unquote(rel.split("#",1)[0])).resolve()
            if target == HERE/"Release.json":
                count += 1
                continue
            check(target.is_relative_to(LAB) and target.exists(), "Broken link " + rel)
            if target.is_file():
                targets.add(target)
            count += 1
    for fn in ("independent/Review.md","independent/original/Receipt.json","Receipt.json",
               "DiagnosticReceipt.json","Audit.json","README.md"):
        check((HERE/fn).is_file(),"Missing evidence " + fn)
    files = {p for p in HERE.iterdir() if p.is_file() and p.name != "Release.json"}
    for folder in (HERE/"independent",HERE/"independent"/"original"):
        files.update(p for p in folder.iterdir() if p.is_file() and
                     p.suffix.lower() in (".py",".csv",".md",".json",".txt",".log"))
    links = targets-files
    checked = audit()
    check(encode(checked) == read(HERE/"Audit.json"),"Reconciliation mismatch")
    return dict(assigned_roles=["Min Replay","Replica"],task="PIP-215",
                files=pins(sorted(files)),references=pins(sorted(links)),local_links=count,
                audited_records=checked)


if __name__ == "__main__":
    require_version()
    action, = sys.argv[1:]
    check(action in ("issue","repeat"),"Use explicit action")
    report = release()
    print("Release.json",output("Release.json",encode(report),action=="issue"),
          len(report["files"]),"files",report["local_links"],"local links")
