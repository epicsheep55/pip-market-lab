"""PIP-370. One read-only reconstruction of the sealed ticket diagnostics."""
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PRIOR=HERE.parent/"round39"
ROLES={
    "impulse":"minimum","reversal":"caps","churn":"reuse","breadth":"nominees",
    "separation":"clocks","efficiency":"charges","range_room":"upper",
    "distance":"distribution","critic":"challenge",
}
INPUTS={
    "Plan.md":"3bc9023c8e075834ad4a8f198975658232ca483f2962578effa46770623f623d",
    "../round39/Plan.md":"9928cc6fa9bf8a7e0fa9b5f438b4f427ae7bc920b56f22cc7e6c19f7b2c2ec8a",
    "../round39/Frozen.json":"271ab2b26a2a9458e05eda47d60544b7f7ac0dd17e0f3aa8a3e147d6b84d0d93",
    "../round39/Results.json":"31693815097e647030f9743c3a74fb312b822d9b1cd04d678e6e41667d8c87ae",
    "../round39/impulse/kucoin.py":"71510fd157fbd26cb667c86a3774aa0e46e5315e8b7b15a3ac15e969f345106b",
    "../round39/reversal/binance.py":"1d38342a250f2881fe57c63c6c1dc5c1856c9861e7e3c8645808aff70e4d01eb",
    "../round39/Review.md":"d7803dd83e1af159cd91cb3f5e9f3facac1d874fc406673a2ea94bd19e6281a9",
    "../../source/Plan.md":"c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    "../../source/Choices.json":"ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "../../source/Picks.csv":"25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "../../source/Reviews.csv":"cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
    "../../source/Receipt.json":"74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "../../source/Cost-inputs.json":"5f88e41b15d5321b4c6a43a018d9d8ce05b6acef86850dfb3ab9340afa9ecf01",
    "../../../teams/quantity_hold/Rules.json":"92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
}


def scalar(x):
    if type(x) in (Decimal,Fraction):
        return str(x)
    raise TypeError(type(x))


def encode(x):
    return (json.dumps(x,indent=2,sort_keys=True,default=scalar,allow_nan=False)+"\n").encode("ascii")


def digest(body):
    return sha256(body).hexdigest()


def manifest():
    for name,pin in INPUTS.items():
        assert digest((HERE/name).read_bytes())==pin,name
    files=["compare.py","verify.py","range_room/Note.md","breadth/Note.md"]
    files+=[k+"/"+v+".py" for k,v in ROLES.items()]
    hashes={f:digest((HERE/f).read_bytes()) for f in files}
    return encode(dict(input_hashes=INPUTS,materials=hashes))


def conditions():
    assert len(sys.argv)==1 and sys.version_info[:2]==(3,12)
    assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode


def check_summaries(r):
    for row in r["aggregates"]:
        label=row["feed"]+"/"+str(row["extra_micro"])
        if row["symbol"]!="ALL":
            continue
        scope=row["scope"]
        clock=r["clock_counts"][label]
        if scope=="all":
            assert row["cases"]==13_636
            assert row["gained80"]==clock["62_to_80"]["added_cases"]
            assert row["further82"]==clock["80_to_82"]["added_cases"]
        else:
            assert row["cases"]==clock["62_to_80"]["nominated_clocks"]
            assert row["gained80"]==clock["62_to_80"]["nominee_gained_clocks"]
            assert row["further82"]==clock["80_to_82"]["nominee_gained_clocks"]
        assert row["beyond82"]+row["no_lot"]==row["still_blocked82"]
        for cap in ("62","80","82"):
            costs=r["cost_counts"][row["feed"]][scope][cap]
            assert row["fit"+cap] == costs["extra_fit" if row["extra_micro"] else "base_fit"]
            assert costs["commission_blocked"]+costs["fixed_only_blocked"]==costs["combined_blocked"]


def build():
    conditions()
    frozen=manifest()
    assert frozen==(HERE/"Frozen.json").read_bytes()
    prior=json.loads((PRIOR/"Results.json").read_bytes())
    assert prior["frozen"]==INPUTS["../round39/Frozen.json"]
    assert prior["rules"]==json.loads((LAB/"teams/quantity_hold/Rules.json").read_bytes())
    mods={k:run_path(str(HERE/k/(v+".py"))) for k,v in ROLES.items()}
    lead=run_path(str(HERE/"compare.py"))
    controls={k:m["tests"]() for k,m in mods.items()}
    controls["lead"]=lead["controls"]()
    assert all(type(n) is int and n>0 for n in controls.values())
    print("Synthetic controls",controls,flush=True)
    result,files=lead["archives"](LAB,mods,prior)
    check_summaries(result)
    assert manifest()==frozen
    result.update(frozen=digest(frozen),tests=controls,
                  files={k:digest(v) for k,v in files.items()},
                  matched_baseline_hashes=28,fee_unit="micro-USDT",
                  conditional=True,live_authority=False,orders=0,verified_quotes=0)
    return dict(files,**{"Results.json":encode(result)})


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    for name,body in build().items():
        assert body==(HERE/name).read_bytes(),name
        print(name,digest(body))
