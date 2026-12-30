"""Cross-check a sealed set of invented end-to-end controls without executing the operator."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
OP=HERE.parents[1]/"operator/sixty"
module=run_path(str(HERE/"inert.py"))
reader=module["reader"]
EXPECTED=dict(
    positive=("observed",2),impact=("entry_impact",1),missing=("entry_impact_unknown",1),
    stale=("entry_stale_or_invalid",1),access=("entry_http",1),wrong=("entry_malformed",1),
    excess=("entry_slippage",1),scope=("entry_unexpected_fields",1),reverse=("exit_malformed",2),
    rank=("unknown_original_rank",0),safety=("adverse_warning",0),sale_missing=("sale_missing",0),
    small=("unsupported_amount",0),sale_bps=("exit_slippage",2),sale_impact=("exit_impact",2),
    off_band=("price_band",1))


def examine(base,version):
    if base.parent!=OP or not base.name.startswith("synthetic"):
        raise ValueError("fixture folders only")
    cases={}
    for label,(expected,required) in EXPECTED.items():
        packet=base/label
        summary=module["test_case"](packet)
        if summary["code"]!=version:
            raise ValueError("fixture version")
        read=lambda name:reader["decode"]((packet/(name+".json")).read_bytes())
        details=read("Detail")
        observations=read("Observations")
        first=observations["cycles"][0]
        r=first["rows"][0] if first["rows"] else {}
        a=r.get("attempt") or {}
        items=details["details"]
        origin=details["diagnostics"][0]["reason"] if details["diagnostics"] else None
        rate=items[0].get("entry_bps") if items else None
        fresh=bool(items and items[0].get("fresh_all"))
        clocks=[j["kind"] for j in details["requests"]]
        independent=dict(case=label,positions=len(observations["cycles"]),halt=details["halt"],starts=clocks,
                         reason=a.get("reason"),admission=origin,minimum=a.get("minimum"),bps=rate,
                         fresh=fresh,rejections=details["guard"])
        wire=(base/(label+".json")).read_bytes()
        if reader["canonical"](independent)!=reader["canonical"](reader["decode"](wire)):
            raise ValueError("operator summary "+label)
        refusal=a.get("reason") or origin or (details["halt"] or {}).get("reason")
        expected_rate=[int(label=="positive"),1] if required else None
        matches=(refusal==expected and sum(k in ("entry","sale") for k in clocks)==required and
                 summary["assignment_fraction"]==expected_rate and fresh==(label=="positive"))
        cases[label]=dict(summary,summary_hash=sha256(wire).hexdigest(),expected_branch=matches,
                          observed_branch=refusal,fresh=fresh)
    return dict(cases=cases,unproved=[k for k,v in cases.items() if not v["expected_branch"]],
                scope="invented data only",authority=False,observations=0,credit=0)


def v3():
    files={"v3.py":"067c85ced5323182212efb10d2bcb2ea9f5020070d3544134d0c83f892552944",
           "controls3.py":"5c7eadf03bb5633f1a9822c2d224eae4d60e03aebf2250c80d5cff82be1fcd3c"}
    if any(sha256((OP/k).read_bytes()).hexdigest()!=v for k,v in files.items()):
        raise ValueError("candidate changed")
    summary=examine(OP/"synthetic3",files["v3.py"])
    if summary["unproved"]!=["positive","reverse"]:
        raise ValueError("original v3 mismatch")
    stamp=1798644126883884700
    upper=Fraction(stamp//1000+1,10**6)
    rounded=Fraction(str(float(stamp)/1e9))
    if rounded != upper or Fraction(stamp,10**9)>=upper:
        raise ValueError("clock boundary")
    return dict(summary,files=files,illustrative_boundary_ns=stamp,
                inference="The float may equal the next microsecond. The intermediate clock was not recorded.")


if __name__=="__main__":
    value=reader["canonical"](v3())
    if value!=(HERE/"SyntheticV3.json").read_bytes():
        raise ValueError("prior check changed")
    print("HOLD",sha256(value).hexdigest(),"positive and reverse not demonstrated")
