"""PIP-332. Read only sealed lab studies and exercise local, fictional decisions."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
LIVE=HERE.parents[1]
EXTRA={
    "evidence50/Result.json":"b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6",
    "fixed/costs/Release.json":"a2f710ff6eadc0d80e364acf4c4b836f85ad8d2292712fd3e42f0e0d4303df8f",
    "fixed/costs/Result.json":"37664b0fdef5026701be8e2e1477c1483f01c535a4048154047448741d2432b9",
    "fixed/costs/Review.md":"33230c3bc7d5f06d863e0c04d46c9b03ffa0fd618cfae7949b70a54807632c8a",
    "fixed/dataset/Followup.json":"3fa9404d299f1aaa00ad1d5e74f69825e2adf243a66132036a2f9b557abf2d9f"
}
SUITES=("controls/recheck","controls/resumed","critic/recheck","critic/resumed")
OTHER=("controls/dependencies","controls/projection","critic/traps","critic/legacy","critic/roster")
READERS=("preview","revised","gate")


def sha(path):
    assert path.is_file() and path==path.resolve(),path
    return sha256(path.read_bytes()).hexdigest()


def package(value):
    return (json.dumps(value,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False)+"\n").encode("utf-8")


def load(module):
    return run_path(str(HERE/(module+".py")))


def recheck():
    outcomes={}
    for name,expected in zip(READERS, ((8,21,0,13),(0,0,0,5),(0,0,0,0)),strict=True):
        gate=load(name)
        failures=[]
        result={}
        for suite,n in zip(SUITES,(123,192,31,19),strict=True):
            test=load(suite)["proof"](gate["assess"],gate["example"])
            assert test["checks"]==n
            gaps=test.get("gaps",[])
            count=test.get("failed",len(gaps))
            failures.append(count)
            result[suite]=dict(checks=n,failures=count,gaps=gaps,first_failure=test.get("first_failure"))
        assert tuple(failures)==expected,(name,failures)
        outcomes[name]=result
    return outcomes


def sources(reader):
    for name,h in EXTRA.items():
        assert sha(LIVE/name)==h,name
    capture=load("receipts")
    trial=capture["proof"](reader["assess"])
    study=json.loads((LIVE/"field/evidence50/Result.json").read_bytes())
    facts=dict(cycles=study["window"],reviewed=sum(x["n"] for x in study["projected_rows"]),
               macro_yes=study["affirmative_votes"]["MACRO_CHIEF"],failed=study["reader_failures"],
               requested=study["reader_requests"],pairs=study["completed_pairs"])
    assert facts==dict(cycles=[17738,17749],reviewed=31,macro_yes=0,failed=9,requested=9,pairs=0)
    price=json.loads((LIVE/"fixed/dataset/Followup.json").read_bytes())
    assert price["synthetic_only"] and not price["approval"] and not price["price_trace"]["actual_provider_observations"]
    assert price["proof_sha256"]==capture["PINS"]["fixed/dataset/Proof.json"]
    assert price["price_oracle"]["nominal_only_failures"]==8 and price["price_oracle"]["price_pairs"]==32
    costs=json.loads((LIVE/"fixed/costs/Result.json").read_bytes())
    assert costs["synthetic"] and all(costs[k] is None for k in ("actual_pair","actual_costs","actual_deposit"))
    for key in ("build","order"):
        row=costs["examples_at_par"]["flat_"+key]
        assert row["bps"]==trial["requested_bps"][key]
        assert row["size"]==trial["entry_raw"] and row["buy_min"]==row["sell_in"]==trial[key+"_lot"]
        assert row["sell_min"]==trial[key+"_return"]
    par=[(x["estimate_per_leg"],x["upper"],x["rates"]["1"]["need95"],x["rates"]["1"]["restore"])
         for x in costs["conditions"] if x["principal"]==500000]
    assert sorted(par)==[(20000,526472,515000,540000),(30000,526472,535000,560000)]
    prior=json.loads((LIVE/"evidence50/Result.json").read_bytes())
    trial.update(task="PIP-332",scope="Synthetic proposals with unchanged archived baseline",
                 baseline=facts,verified_trades=0,next_action=prior["checks"][1]["condition"],
                 nominal_only_failed_examples=[8,32],units="Amounts and returns in micro-USDC. Lots in raw token units.",
                 build_same_price_at_par=[dict(fee_each=fee,ceiling=cap,need95=need,restore=restore)
                                          for fee,cap,need,restore in sorted(par)])
    return trial,EXTRA|capture["PINS"]


def checked():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [x["id"] for x in owners]==["evidence50","controls","critic"]
    for key in ("file","task"):
        assert len({x[key] for x in owners})==3
    scripts=[name+".py" for name in READERS+SUITES+OTHER+("receipts","verify")]
    notes=["Handoffs.md","Review.md","critic/OperatorCheck.md"]
    files={n:sha(HERE/n) for n in scripts+notes+["Owners.json"]}
    assert all(set(x)=={"id","file","task"} and x["file"] in scripts for x in owners)
    for note in notes:
        path=HERE/note
        for link in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf-8")):
            dest=(path.parent/link).resolve()
            assert dest.is_relative_to(LIVE) and (dest in (HERE/"Proof.json",HERE/"Result.json") or dest.is_file()),(note,link)
    tests={n:load(n)["proof"]() for n in OTHER}
    assert [v["checks"] for v in tests.values()]==[56,18,8,5,66]
    roster=tests["critic/roster"]
    assert [roster[x] for x in ("teams","roles","distinct_proofs","owner_lists","handoff_notes","direct_proof_links")]==[11,33,66,22,18,35]
    versions=recheck()
    final=load("gate")
    result,sources_used=sources(final)
    assert result["market"]==[1,4] and result["fresh_sales"]==[0,100]
    payload=package(result)
    receipt=dict(result_sha256=sha256(payload).hexdigest(),sources_in_live33=sources_used,
                 files=files,variants=versions,independent=tests)
    return {"Result.json":payload,"Proof.json":package(receipt)}


if __name__=="__main__":
    for name,data in checked().items():
        if data!=(HERE/name).read_bytes():
            raise ValueError("Mismatch in "+name)
        print(name,sha256(data).hexdigest())
    print("First refusals preserved. Order 74 and Build 75 remain separate. Unchanged 1/4, 0/100.")
