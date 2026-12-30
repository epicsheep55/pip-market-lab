"""Match each of the five frozen version 3 suites against the pinned fourth copy."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import revision3 as v3
import bindings as b
from lab import require

FOLDER = "pool_proof/v4/scratch"
MANIFEST = "93f3a1f9654c3a63174ba83b425781577058a9e4efa15450cc9b2387c0e52d0e"
FEED = "b4fc6cca963bd87e943a2f98917e0594b02612cc74bdc18126015d3c8b2cdf6b"
PRIOR = dict(ballot="12dd14cc896d3684330deba8175ea3015617f72b695721f9fc66b27e00bb3d7d",
             history="8ce5486e605f0c84917465f39f007f4cb4068061e1806c33056799da70c3a1a6",
             visible="6803f15ab24225340409ff4f5e63ec408b714be7b75c58ddd88437c5eefe1a48",
             pairs="ad6e183350a5adf2ef1c86fadee588c033395385821f0ac32a179ad3b33fcd8f",
             reserves="6b0ab3d434133aa8da561c2e47baa9d74094f57ee43ad05d6944da4aecc7cb9b")


async def run(name):
    source = HERE/("PIP85-v3-"+name+".json")
    require(b.pin(source)==PRIOR[name],"preserved evidence changed")
    old=json.loads(source.read_bytes())
    require(old["checker"]==b.pin(HERE/"revision3.py"),"runner changed")
    # Redirect only the in-memory investigation harness, keeping its exact controls.
    v3.FOLDER,v3.MANIFEST,v3.FEED=FOLDER,MANIFEST,FEED
    new=await v3.run(name)
    x,y=old["data"],new["data"]
    if name in ("visible","reserves","pairs"):
        for field in ("source","feeds","manifest"):
            x.pop(field,None)
            y.pop(field,None)
    require(x==y and old["comparison"]==new["comparison"],"earlier case changed "+name)
    return dict(study=name, input_v3=PRIOR[name],identical_results=True,manifest=MANIFEST,
                feed=FEED,checker=b.pin(Path(__file__)),matching_data=y,external_calls=0)


if __name__=="__main__":
    require(len(sys.argv)==2 and sys.argv[1] in PRIOR,"one suite per interpreter")
    print(json.dumps(asyncio.run(run(sys.argv[1])),indent=2,sort_keys=True))
