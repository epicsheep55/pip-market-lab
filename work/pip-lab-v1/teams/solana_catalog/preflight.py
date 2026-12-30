"""One local source receipt. Runs only the named synthetic and offline proof scripts."""
import sys,subprocess,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import visit as v

AUTHORS=("preflight.py","benchmark.py","Generated.json","docs/verify.py",
         "first/Plan.md.txt","first/visit.py.txt","first/timing-visit.py.txt",
         "first/timing-tests.py.txt","first/timing-screen.py.txt")
REVIEW=("Challenge.md","TimeRevision.md","Review.md","Seal.json","TimeSeal.json",
        "fixtures.py","compare.py","pages.py","revision.py","seal.py",
        "Matched-1dc2bb3c42eb.json","Checks-1dc2bb3c42eb.json","Aliases-790d54947619.json",
        "receipt.py","counterexamples.py","aliasing.py","Score1.json","Score2.json",
        "Matched-ed433fb98078.json","Checks-ed433fb98078.json","First-receipt.txt")
SCRIPTS=(("tests.py",),("docs/verify.py",),("independent/revision.py","check"),
         ("independent/counterexamples.py",),("independent/aliasing.py",),("benchmark.py","check"))
def hashes(names):
    return {n:v.digest(v.material(v.HERE/n)) for n in names}

def call(args):
    proc=subprocess.run([sys.executable,"-B","-I","-S",str(v.HERE/args[0]),*args[1:]],
            cwd=str(v.HERE),timeout=90,capture_output=True,check=True)
    if args[0]=="tests.py":
        v.require(re.search(rb"Ran 23 tests ",proc.stderr) and proc.stderr.strip().endswith(b"OK"),"unit")
    if args[0]=="docs/verify.py":
        v.require(v.untrusted(proc.stdout)==v.untrusted(v.material(v.HERE/"docs/Verified.json")),"refs")
    return args[0]
def examine():
    inputs=v.pinned()
    audit=hashes(["independent/"+n for n in REVIEW])
    extra=hashes(AUTHORS)
    results=[call(s) for s in SCRIPTS]
    v.require(inputs==v.pinned() and hashes(audit)==audit and hashes(extra)==extra,"drift")
    return dict(clock=v.PIN211,inputs=inputs,review=audit,ancillary=extra,
                executed=results,market_calls=0,scope="offline checks only")

def main():
    v.require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
              and sys.version_info[:2]==(3,12),"environment")
    if sys.argv[1:]==["freeze"]:
        v.require(not any((v.HERE/n).exists() for n in ("Freeze.json",v.START,v.REPORT)),"already_started")
        result=examine()
        v.interlock()
        h=v.create("Freeze.json",dict(**result,freeze_ms=v.now()))
        v.lock(h)
        print("frozen",h)
    elif len(sys.argv)==3 and sys.argv[1]=="check":
        h=sys.argv[2]
        v.lock(h)
        snapshot=v.untrusted(v.material(v.HERE/"Freeze.json"))
        snapshot.pop("freeze_ms")
        v.require(snapshot==examine(),"validation")
        print("matched",h)
    else:raise ValueError("Explicit local step required")
if __name__=="__main__":
    main()
