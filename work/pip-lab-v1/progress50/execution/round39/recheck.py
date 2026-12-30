"""Audit the three study copies using synthetic cases only."""
import json,runpy,subprocess,sys
from pathlib import Path
from hashlib import sha256

HERE=Path(__file__).resolve().parent
SCOPES={"cash_cap":"optional fields","critic":"alias fixture challenge",
        "exact_units":"split fees","fee_room":"precision","lot_floor":"percentage span",
        "quote_guard":"retry reset","repeat_asset":"shared scheduling",
        "setup_cost":"other callers","stop_gap":"wire decoding"}


def queue(follow_up):
    kit=runpy.run_path(str(HERE/"repeat_asset/test.py"))
    kit["pins"]["refined"]=follow_up["FIX"]
    rows=kit["responses"](False)
    evidence=[]
    for order,latency,overlap,expected in (
        ("AB",.1,True,("","B","B")),
        ("ABC",.1,True,("C","BC","BC")),
        ("ABC",3.5,True,("C","B","B")),
        ("ABC",3.5,False,("C","BC","BC")),
        ("CAB",3.5,True,("C","C","C"))):
        example=dict(order=order,response_seconds=latency,concurrent=overlap,readers={})
        for version,target in zip(("before","revision","refined"),expected,strict=True):
            engine=kit["Queue"](version,rows,latency)
            outcomes,calls=engine.evaluate_batch(order,overlap=overlap)
            done=sorted(k for k,v in outcomes.items() if v=="verified")
            assert done==list(target)
            example["readers"][version]=dict(complete=done,events=calls)
        evidence.append(example)
    return evidence


def run():
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
    assert __debug__ and sys.dont_write_bytecode
    static=runpy.run_path(str(HERE/"audit.py"))["run"]()
    paired=runpy.run_path(str(HERE/"paired.py"))["run"]()
    follow=runpy.run_path(str(HERE/"refined.py"))
    result=follow["run"]()
    timing=queue(follow)
    people=[dict(name="execution",scope="static diff and fixed versus shared states",passed=True)]
    for owner,scope in SCOPES.items():
        test=HERE/owner/"test.py"
        out=subprocess.check_output([sys.executable,"-X","utf8","-B","-I","-S",str(test)],
                                   cwd=test.parent,timeout=120,encoding="utf8")
        assert out and (test.parent/"Note.md").is_file()
        people.append(dict(name=owner,scope=scope,passed=True,test_sha256=sha256(test.read_bytes()).hexdigest()))
        print(owner,"passed",flush=True)
    data=dict(study="PIP-363",static=static,first_revision=paired,refined=result,queue=timing,
              contributors=len(people),owners=people,synthetic=True,app_suites=0,real_requests=0,approvals=0)
    contents=(json.dumps(data,indent=2,sort_keys=True)+"\n").encode()
    target=HERE/"Results.json"
    if sys.argv[1:]==["--record"]:
        with target.open("xb") as stream:stream.write(contents)
    assert target.read_bytes()==contents
    print("Results.json",sha256(contents).hexdigest())


if __name__=="__main__":
    run()
