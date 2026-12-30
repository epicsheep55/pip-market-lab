"""Run in Python 3.12 isolated mode. Seals must predate market reconstruction."""
from datetime import datetime, UTC
from pathlib import Path
import runpy
import json
import sys

HERE=Path(__file__).resolve().parent
def script(name):
    return runpy.run_path(str(HERE/(name+".py")))

source=script("sources")
save,require,sha,checked=(source[x] for x in ("save","require","sha","checked"))


def seal(create=False):
    source["authenticate"]()
    files=["verify.py","sources.py","arithmetic.py","envelope.py","fixtures.py","Design.md","../Freeze.json"]
    pins={n:sha(checked(HERE/n)) for n in files}
    target=HERE/"Seal.json"
    if create and not target.exists():
        save("Seal.json",dict(study="PIP-190",task="independent challenge",utc=datetime.now(UTC).isoformat(),
                              sha256=pins))
    require(json.loads(checked(target))["sha256"]==pins,"sealed code changed")
    return sha(checked(target))


def audit():
    code_hash=seal()
    tests=save("Synthetic.json",script("fixtures")["test"]())
    print("Synthetic checks verified")
    coverage,eligible=source["rebuild"]()
    print("Rebuilt calendars and original prices",coverage["summary"])
    money=script("arithmetic")
    results={k:money["price"](*r) for k,r in eligible.items()}
    paired=money["pairing"](results)
    limits=script("envelope")["ranges"](eligible,results,paired)
    require(code_hash==seal(),"changed while running")
    out={"Seal.json":code_hash,"Synthetic.json":tests}
    for name,rows in [("Sources.json",coverage),("Accounts.json",results),("SameRule.json",paired),
                      ("Dominance.json",limits)]:
        out[name]=save(name,rows)
    receipt=dict(sha256=out, eligible=len(eligible),rates=51*len(eligible),joint_rules=len(paired),
                 named=16*len(eligible), sales=sum(len(z[0]) for z in eligible.values()),
                 observations=sum(v["scheduled"] for v in coverage["calendars"].values()))
    print("Independent result",save("Independent.json",receipt))
    print(receipt)


if __name__=="__main__":
    command,=sys.argv[1:]
    if command=="seal":
        print("Code and source digests",seal(True))
    elif command=="test":
        seal()
        print(save("Synthetic.json",script("fixtures")["test"]()))
    elif command=="run":
        audit()
    else:
        raise ValueError("seal, test or run")
