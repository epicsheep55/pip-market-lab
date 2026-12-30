"""Read only preregistered fictional test cases, never a field observation."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
reader=run_path(str(HERE/"second.py"))
NAMES=("access excess impact missing off_band positive rank reverse safety sale_bps sale_impact "
       "sale_missing scope small stale wrong").split()


def test_case(folder):
    raw=(folder/"Research.json").read_bytes()
    reg=reader["decode"](raw)
    if reg.get("synthetic") is not True:
        raise ValueError("synthetic examples only")
    obs=(folder/"Observations.json").read_bytes()
    detail=(folder/"Detail.json").read_bytes()
    logged=reader["decode"](detail)
    rounds=[(folder/f"Round{i}.json").read_bytes() for i in (1,2,3)]
    cuts=[(folder/("Cut%02d.json"%item["position"])).read_bytes() for item in logged["cuts"]]
    result=reader["calculate"](raw,obs,detail,rounds,cuts)
    if result["synthetic"] is not True or result["credit"]!=0 or result["live_authority"] is not False:
        raise ValueError("origin mismatch")
    return dict(code=reg["code"],assignment_fraction=result["availability"],reasons=result["reasons"],
                excluded=result["unassigned_reasons"],requests=result["requests"],
                guard=logged["guard"],cut_count=result["cuts"]["verified"],
                hash=sha256(reader["canonical"](result)).hexdigest())


def examine():
    root=HERE.parents[1]/"operator/sixty/synthetic"
    results={name:test_case(root/name) for name in NAMES}
    for name,row in results.items():
        expected=None if name in ("rank","safety","sale_missing","small") else [int(name=="positive"),1]
        if row["assignment_fraction"]!=expected:
            raise ValueError(name)
    early=[k for k,x in results.items() if x["assignment_fraction"]==[0,1]
           and not x["requests"].get("entry",0)]
    return dict(invented_only=True,cases=results,held_before_price_route=early,
                verified_trades=0,live_authority=False)


if __name__=="__main__":
    raw=reader["canonical"](examine())
    if raw!=(HERE/"SyntheticV2.json").read_bytes():
        raise ValueError("original sample changed")
    print("PASS 16 fictional trials",sha256(raw).hexdigest())
