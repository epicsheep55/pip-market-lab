"""PIP-405. Compare only the changed publication and its separate historical follow-ups."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
import sys
import unittest


HERE=Path(__file__).resolve().parent
ROLES={
    "evidence50":"Rebuild both versions from their predecessor and test all advancement claims.",
    "calculator":"Trace the tenth rule to its eight historical case balances and sensitivity tests.",
    "controls":"Combine the prior nine with the tenth without double-counting the daily baseline.",
    "months":"Reconcile the 200 continuing and restart outcomes to four-month bars.",
    "fees":"Reconcile the separate PIP-400 controls, reserving charges before sizing.",
    "regimes":"Compare the separate PIP-395 stricter rule to all eight original cases.",
    "outliers":"Compare PIP-387 language and counts with the prior window and the delay rejection.",
    "progress_bars":"Check all new percentage labels, historical and progress denominators.",
    "status":"Review relative destinations, QA coverage and installed versus preview differences.",
    "critic":"Challenge duplicated sales, mixed dates, cash definitions and the role of costs.",
}


def load(path,label):
    assert path.resolve()==path and path.is_relative_to(HERE)
    spec=spec_from_file_location(label,path)
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(raw):
    return sha256(raw).hexdigest()


def encode(x):
    return (json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def tests(owner,folder,script):
    name="test_"+script
    saved=sys.path[:]
    try:
        sys.path.insert(0,str(folder))
        module=load(folder/name,"review_"+owner)
        log=StringIO()
        suite=unittest.defaultTestLoader.loadTestsFromModule(module)
        result=unittest.TextTestRunner(stream=log,failfast=True).run(suite)
        if not result.wasSuccessful() or not result.testsRun or result.skipped or result.expectedFailures:
            raise AssertionError(log.getvalue())
    finally:
        sys.path[:]=saved
        sys.modules.pop("audit",None)
    return dict(id=owner,team="evidence",contribution=ROLES[owner],methods=result.testsRun,
                check=(folder/name).relative_to(HERE).as_posix())


def checked():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit("Use Python 3.12 -B -I -S with no extra arguments.")
    lead=load(HERE/"delta.py","_lead_51")
    data,pins=lead.inputs()
    approved=set(data)
    model=lead.rebuild(data)
    receipt=lead.gate(model,data)
    html=data[lead.PAGE].decode("utf8")
    members=[tests("evidence50",HERE,"delta.py")]
    sections={}
    for owner in list(ROLES)[1:]:
        folder=HERE/owner
        audit=load(folder/"audit.py","_static51_"+owner)
        for name,pin in audit.SOURCES.items():
            assert pins.get(name)==pin, name
            approved.add(name)
        section=audit.proof(deepcopy(model),html)
        assert "result" in section and type(section["issues"]) is list
        sections[owner]=section
        members.append(tests(owner,folder,"audit.py"))
    assert len(members)==len({person["id"] for person in members})==10
    assert lead.inputs()==(data,pins)
    assert set(lead.EXTRA).issubset(approved)
    assert all(digest(lead.read(k,pins[k]))==pins[k] for k in approved)
    assert receipt["primary"]["after_excluding_top_asset_and_modeled_costs"]=={
        "full":{"above":10,"equal":0,"below":30},"restart":{"above":4,"equal":0,"below":36}}
    sections["lead"]={
        "versions_reproduced":[lead.BASE[lead.DRAFT],lead.BASE[lead.PAGE]],
        "raw_observations_reprocessed":False,"browser_run":False,
        "resolution":"All 80 unrounded no-cost values differ from $8. The current loss counts are supported.",
        "scope":"PIP-395 and PIP-400 are separately pinned follow-ups. Neither is in the published model."}
    result={"Receipt.json":encode(receipt),"Evidence.json":encode(sections),"Contributions.json":encode(members)}
    methods=sum(x["methods"] for x in members)
    summary=dict(task="PIP-405",passed=methods,methods=methods,failed=0,
                 page=lead.BASE[lead.PAGE],sources={k:pins[k] for k in sorted(approved)},
                 findings={name:digest(raw) for name,raw in result.items()},
                 code={file.relative_to(HERE).as_posix():digest(file.read_bytes())
                       for file in sorted(HERE.rglob("*.py"))},
                 score_change=0,verified_trades=0,live_authority=False)
    result["Tests.json"]=encode(summary)
    return result


if __name__=="__main__":
    for name,raw in checked().items():
        path=HERE/name
        if path.resolve()!=path or path.read_bytes()!=raw:
            raise ValueError("Changed retained report " + name)
        print(name,digest(raw))
    print("Both versions agree. Two exploratory follow-ups remain outside the ten-rule totals.")
