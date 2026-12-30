"""Offline reproduction over synthetic cases and sealed aggregate inputs."""
import json
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent


def need(x):
    if not x:
        raise AssertionError("proof changed")


def load(name):
    return run_path(str(HERE/(name+".py")))["check"]()


def reference():
    raw=(HERE.parents[1]/"field/routing/Result.json").read_bytes()
    need(sha256(raw).hexdigest()=="e26a1be6d2ab9d3c41f4fd7393802ca071d0a00259203c580725b9a7d0e940d8")
    item=json.loads(raw)["evidence"]["summary"]
    count=item["labels"]["entry_split_refused"]
    need(count==9 and not item["missing"] and item["slot_count"]==12)
    return {"prior_cycles":12, "entry_split_labels":count,"actual_split_subtype":None,
            "actual_hop":None,"new_observations":0}


def proof():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    first=load("coverage/check")
    earlier=load("critic/check")
    simulator=run_path(str(HERE/"lead/probe.py"))
    demo=simulator["extract"](*simulator["failure"]("build","entry","split_refused",
                     "unsupported route split",("bps_null","audited")))
    need(demo["result"]=="refused" and demo["split"]=="bps_null")
    return {"unapplied":True, "observational_only":True, "technical_authority":False,
            "reference":reference(), "synthetic_projection_example":demo,
            "source_cases":first["synthetic_cases"],
            "first_failure_combinations_per_side":len(first["precedence"]),
            "ambiguous_label_inferences":first["failed_label_inferences"],
            "isolated_reader":earlier, "guard_integration":load("coverage/bound"),
            "projection_checks":load("lead/probe"), "retained_initial_failure":load("lead/failed"),
            "view_keys":sorted(demo.keys())}


def serialized():
    return (json.dumps(proof(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def followup():
    raw=(HERE/"Proof.json").read_bytes()
    need(sha256(raw).hexdigest()=="df1398513a5a156515122aa5170b17fbb1435072fd5f7a346fbf55e5d661d0f6")
    need(raw==serialized() and __debug__)
    residual=load("coverage/residual")
    need(residual["incomplete_age_accepted"]==0 and residual["individual_residuals_rejected"]==48)
    check_range=load("coverage/range_case")
    need(check_range["ambiguous_legs"]==2 and check_range["requests"]==0)
    need(all(item["band_passes"]==[True,False] for item in check_range["examples"].values()))
    return dict(proof_sha256=sha256(raw).hexdigest(),
                diagnostic_sha256=sha256((HERE/"diagnostic.py").read_bytes()).hexdigest(),
                synthetic_only=True, residual=residual, clock=load("coverage/clock"),
                reader=load("critic/bound"), ordered_batch=load("lead/binding"),
                price_trace=load("lead/trace"), price_oracle=load("critic/nominal"),
                earlier_subtypes_recovered=0, new_network_requests=0, approval=False)


def check():
    actual=followup()
    data=(HERE/"Followup.json").read_bytes()
    need(data==(json.dumps(actual,sort_keys=True,indent=2,allow_nan=False)+"\n").encode())
    people=json.loads((HERE/"Owners.json").read_bytes())
    need([r["id"] for r in people]==["dataset","coverage","critic"])
    need(all(set(r)=={"id","file","task"} and (HERE/r["file"]).is_file() for r in people))
    need(all((HERE/filename).is_file() for filename in ("Review.md","Handoffs.md")))
    return {"proof_sha256":actual["proof_sha256"],"followup_sha256":sha256(data).hexdigest(),
            "reviewers":len(people),"verified":True,"applied":False}


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
