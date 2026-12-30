"""Publish the checked snapshot, excluding raw logs, private data and live processes."""
from __future__ import annotations
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile
from publish_tables import facts,historical,replay,hourly_docs,encode,load,ROOT
from publish_findings import findings
from ship import checked,digest,publish,BUNDLE,DEST
from render import render
from package_verify import require,validate_report

STUDIES=("Protocol","Observation","Exploratory","Reference","Deferred","Size-experiment",
    "Price-experiment","Forward-replays","Hourly","Participation","PriceCoverage","Shared-account","Eight-dollars","Forecast-check","Public-continuity","Pattern-check","Cost-screen")

def protocol():
    docs=["# Study records\n\nThe sections below reproduce the original designs. Timing is in UTC. File references inside these sections refer to working files. See [Research notes](Research-notes.md) for the combined interpretation."]
    for name in STUDIES:
        docs.append((ROOT/(name+".md")).read_text("utf-8").strip())
    return encode("\n\n---\n\n".join(docs))

def prepare():
    d=load(ROOT/"reportdata.json")
    html=render(d).encode("utf-8")
    require(html==(ROOT/"preview.html").read_bytes(),"Regenerate dashboard after any edit")
    origin=historical()
    latest=replay(d["generated"])
    hours=list(hourly_docs())
    out=facts(d,origin,latest,hours)
    out.update({"Comparison.html":checked(html),"Findings.md":encode(findings(d,origin,latest)),
        "Research-notes.md":(ROOT/"Methods.md").read_bytes(),"README.md":(ROOT/"Guide.md").read_bytes(),
        "verify.py":(ROOT/"package_verify.py").read_bytes(),"Protocol.md":protocol()})
    return {name:checked(data)for name,data in out.items()}

def check(temp):
    with tempfile.TemporaryDirectory(prefix="validate-delivery-",dir=ROOT)as td:
        folder=Path(td)
        for name,data in temp.items():
            require((folder/name).parent==folder,"File path")
            (folder/name).write_bytes(data)
        manifest="".join(digest(value)+"  "+f+"\n"for f,value in sorted(temp.items()))
        (folder/"Manifest.sha256").write_text(manifest,encoding="utf8",newline="\n")
        results=validate_report(folder)
    return results

def check_bundle():
    base=DEST.parent/BUNDLE
    with ZipFile(base) as z:
        require(not z.testzip(),"Zip content")
        names={r.split("  ",1)[1] for r in (DEST/"Manifest.sha256").read_text().splitlines()}
        names.add("Manifest.sha256")
        require(set(z.namelist())==names and len(z.namelist())==len(names),"Archive list")
        for file in names:require(z.read(file)==(DEST/file).read_bytes(),"Archive contents")
    return validate_report(DEST)

if __name__=="__main__":
    require(sys.argv[1:] in [[],["--publish"],["--check"]],"Mode")
    if sys.argv[1:]==["--check"]:print(check_bundle())
    else:
        files=prepare()
        qa=check(files)
        print("Local checks",qa,flush=True)
        if sys.argv[1:]==["--publish"]:
            publish(files,bundle=True)
            require(qa==check_bundle(),"Published checks")
            print("Verified package",(DEST.parent/BUNDLE).stat().st_size,"bytes")
