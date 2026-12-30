"""Freeze and check the observation controls. This is a reproducibility aid."""
from pathlib import Path
from hashlib import sha256
from time import time
import sys
from records import ROOT,STAGED,utc,load,save
from strategy import START,END
from research import day_bridge as db

FILES=("records.py","prices.py","pool_marks.py","quote_only.py","strategy.py","wallet_model.py",
       "cost_replay.py","social_signals.py","forward.py","Protocol.md","Observation.md",
       "rent.json","decimals.json","design.json","machine.json","machine_costs.json",
       "machine_costs.py","historic.py","test_observation.py")
DEPS=("research/day_bridge.py","research/policy.py","research/probe.py","data/entry_quotes.py",
      "core/voting_engine.py","core/models.py","core/storage.py","live/tokens.py")
def checksum(path):
    return sha256(path.read_bytes()).hexdigest()

def current():
    hashes={}
    for f in FILES:hashes[f]=checksum(ROOT/f)
    for f in DEPS:hashes["staged/"+f]=checksum(STAGED/f)
    for leaf in sorted((ROOT/"prices").glob("*.json")):
        hashes["design-prices/"+leaf.name]=checksum(leaf)
    for name,(stub,fixed) in db._FILES.items():
        db.component(name)
        hashes["day-trader/"+name]=fixed
    return hashes
def verify():
    src=load(ROOT/"frozen.json")
    if not (src["files"]==current() and src["start"]==START and src["end"]==END and
            src["created"]<START):
        raise ValueError('Frozen material differs from the initial study')
    return src
if __name__=="__main__":
    if sys.argv[1:]==["begin"]:
        assert time()<START
        save(ROOT/"frozen.json",dict(files=current(),created=time(),start=START,end=END))
    status=verify()
    print("UTC",utc(status["created"]),len(status["files"]),"files.",checksum(ROOT/"frozen.json"))
