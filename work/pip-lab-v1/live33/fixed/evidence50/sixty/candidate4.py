"""Read-only v4 qualification against the already sealed independent adjudicator."""
import ast
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
OP=HERE.parents[1]/"operator/sixty"
VERSION="c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f"
PINS={"v4.py":VERSION,
      "controls4.py":"3622e26295c966c4d3f80e71df708c2a17a9438afc151639a05b7b9f6cf7be38",
      "Sources.json":"b218a5faa3f500e153a1b2bdd7c26773b98c68b287fb27d51c4305f23a3d6917",
      "Plan.md":"700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860"}
SEAL="1e91328be2a451e9c0d853863207e61e27ea60436d5e959aea06a8b369856a72"


def check():
    digest=lambda file:sha256(file.read_bytes()).hexdigest()
    if digest(HERE/"Reader.json")!=SEAL or any(digest(OP/k)!=v for k,v in PINS.items()):
        raise ValueError("changed registration")
    reader=json.loads((HERE/"Reader.json").read_bytes())
    if any(digest(HERE/key)!=pin for key,pin in reader["files"].items()):
        raise ValueError("scoring code changed")
    source=ast.parse((OP/"v4.py").read_bytes())
    paths=ast.literal_eval(next(node.value for node in source.body if isinstance(node,ast.Assign)
                                and getattr(node.targets[0],"id",None)=="SOURCES"))
    deps=json.loads((OP/"Sources.json").read_bytes())
    if deps!={key:digest(HERE.parents[1]/name) for key,name in paths.items()}:
        raise ValueError("source mismatch")
    trial=run_path(str(HERE/"trial.py"))
    result=trial["examine"](OP/"synthetic4",VERSION)
    # Require the two exact measurements and their actual returned rates.
    for name,case in result["cases"].items():
        packet=OP/"synthetic4"/name
        data=json.loads((packet/"Detail.json").read_bytes())
        reg=json.loads((packet/"Research.json").read_bytes())
        if reg["pins"]!=deps or reg["synthetic"] is not True or reg["plan"]!=PINS["Plan.md"]:
            raise ValueError("packet scope")
        if name=="positive" and case["expected_branch"]:
            leg=data["details"][0]
            if (leg["entry_bps"],leg["sale_bps"],leg["entry_minimum"],leg["measures"]["sale"]["minimum"])!=(74,74,595560,591153):
                raise ValueError("positive lot mismatch")
        if name in ("excess","sale_bps") and case["expected_branch"]:
            if data["details"][0]["entry_bps" if name=="excess" else "sale_bps"]!=75:
                raise ValueError("reported rate missing")
    result.update(version=VERSION,reader=SEAL,source_hashes=PINS,unresolved_costs=True,
                  judgement="hold" if result["unproved"] else "offline endpoint controls passed")
    return trial["reader"]["canonical"](result)


if __name__=="__main__":
    raw=check()
    if raw!=(HERE/"SyntheticV4.json").read_bytes():
        raise ValueError("v4 record changed")
    print(json.loads(raw)["judgement"],sha256(raw).hexdigest())
