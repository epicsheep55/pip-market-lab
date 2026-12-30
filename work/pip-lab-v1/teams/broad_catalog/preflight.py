"""Seal or verify the methodology. This script does not invoke the public reader."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run
def verify(mode):
    run.isolated()
    logs=run.raw("Synthetic.log").decode("utf-8")
    run.need("Ran 17 tests" in logs and logs.rstrip().endswith("OK"),"incomplete")
    sources=run.sources()
    evidence=["First-test.md","Synthetic.log","preflight.py","README.md"]
    evidence += ["independent/"+k for k in ("Seal.json","Agreement.json","Chronology.json","Attribution.json","Review.md","Sources.md")]
    payload=dict(version="PIP-236",new_market_calls=0,method=sources,method_sha256=run.digest(run.encode(sources)),
                 evidence={n:run.digest(run.raw(n)) for n in evidence},attribution=run.HREF)
    if mode==["seal"]:
        run.need(not run.full(run.SCHEDULE).exists(),"already_scheduled")
        run.save("Preflight.json",payload)
    else:
        run.need(mode==["check"],"check")
    pinned,digest=run.load("Preflight.json")
    run.need(pinned==payload,"changed")
    print("preflight",digest,"method",payload["method_sha256"])
if __name__=="__main__":
    verify(sys.argv[1:])
