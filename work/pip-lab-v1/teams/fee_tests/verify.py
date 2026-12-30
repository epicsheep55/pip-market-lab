"""One-step offline verification of the frozen calculation and separate supplement."""
import argparse
import json
import subprocess
import sys

from freeze import HERE, sha, need
from replay import LOCK


def verify(originals=False, write=False):
    for script in ("replay.py","posthoc.py","test_fees.py","critic/critic.py","critic/test_critic.py"):
        cmd=[sys.executable,"-B",str(HERE/script)]
        if originals and script in ("replay.py","critic/critic.py"):
            cmd.append("--originals")
        subprocess.run(cmd,cwd=(HERE/script).parent,check=True)
    files=sorted([p for p in HERE.rglob("*") if p.is_file() and p.name!="receipt.json" and p.suffix!=".pyc"])
    hashes={p.relative_to(HERE).as_posix():sha(p.read_bytes()) for p in files}
    need(hashes["Frozen.json"]==LOCK,"design")
    result=dict(method=LOCK,primary="report.json",supplement="posthoc.json",sizing_grid=42,
        model_cases=56,tests=18,distinct_delayed_paths=4,independent_quote_sequences=1,
        orders_submitted=0,proven_qualifying_trades=0,source_folders={
            "public":"outputs/Pip-Leap","prior":"work/pip-lab-v1/teams/onchain/quotes/sources"},
        files=hashes)
    out=HERE/"receipt.json"
    data=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    if write and not out.exists():
        with out.open("xb") as f:
            f.write(data)
    need(out.read_bytes()==data,"receipt")
    print("Receipt verified",sha(data))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--originals",action="store_true")
    parser.add_argument("--write",action="store_true")
    a=parser.parse_args()
    verify(a.originals,a.write)
