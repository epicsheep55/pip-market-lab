"""Replay only fixed, isolated synthetic tests. Never import the study."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[1]
CANDIDATE="6ab506d2386fa611c10dbdf27144067b1bca92f2f1d2f778208572325fbf12ee"
TESTS=("binding.py","controls/enrollment.py","critic/check.py","accounting.py")
EXTRA={
 "operator/trial02/data/recheck.py":"752438ca6a201916a83621086ad9e605350414d74410f94b0e980ba3f3d7249c",
 "operator/trial02/agents/proof.py":"74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
 "dataset/field/collector.py":"205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e"}


def checksum(path):
    assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(FIXED)
    return sha256(path.read_bytes()).hexdigest()


def check():
    if not __debug__:
        raise RuntimeError("Assertions required")
    raw=(FIXED/"operator/study/candidate.py").read_bytes()
    if sha256(raw).hexdigest()!=CANDIDATE:
        raise ValueError("Unreviewed prototype")
    for n,digest in EXTRA.items():
        assert checksum(FIXED/n)==digest,n
    source=raw.decode()
    for term in ("self.phase=fence.stage","f.stage=clocks()","METHODS='ABBA'+'BAAB'+'ABBA'",
        "20_000_000_000-elapsed(self.phase,clocks())","if not f.open():break",
        "tests[slot]=item","start[slot]['preflight']=status=='assigned'","self.failed=self.pair.fail('expired','pair_elapsed')"):
        assert term in source,term
    modules={n:run_path(str(HERE/n)) for n in TESTS}
    records={n:module["proof"](source) for n,module in modules.items()}
    selection,order,challenge,receipt=records.values()
    assert (selection["conditional_positives"],selection["negative_controls"])==(48,10)
    assert (order["checks"],challenge["checks"])==(35,13)
    assert challenge["first_discrepancy"]["reported"]=="pair_elapsed"
    assert receipt["availability"]==[0,3] and receipt["rescued_us"]==39_999_999
    assert [x["id"] for x in json.loads((HERE/"Owners.json").read_bytes())]==["evidence50","controls","critic"]
    for link in re.findall(r"\]\(([^)]+)\)",(HERE/"Review.md").read_text(encoding="utf-8")):
        if link!="Result.json":
            checksum(HERE/link)
    files={name:checksum(HERE/name) for name in (*TESTS,"Review.md","Owners.json","verify.py")}
    result=dict(candidate=CANDIDATE,files=files,checks=records,synthetic_only=True,observations=0,
                defects=["queue expiry attributed to pair","exceptional recovery can backdate a missing clock"],
                release_verified=False,market=[1,4],fresh_sales=[0,100],credit_added=0,live_authority=False)
    return (json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode()


if __name__=="__main__":
    record=check()
    if (HERE/"Result.json").read_bytes()!=record:
        raise ValueError("Offline test drift")
    print("Reproduced two reporting defects on the reviewed prototype",sha256(record).hexdigest())
