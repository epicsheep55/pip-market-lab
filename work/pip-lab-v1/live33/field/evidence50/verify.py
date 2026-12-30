"""Field ruling. Fixed anonymous aggregates only. Never executes the operator's collector."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import re

D=Path(__file__).resolve().parent
LIVE=D.parents[1]
RECEIPT="3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"
AUDIT="3dfdd68334c6cffd2eba15494fa5af8948501e7a3c34b56a82387ac9ff6e50eb"


def fixed(path,digest):
    if path.resolve()!=path:
        raise ValueError("Unfixed source")
    raw=path.read_bytes()
    if sha256(raw).hexdigest()!=digest:
        raise ValueError("Changed input "+path.name)
    return raw


def checked():
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    original=fixed(D/"Audit.json",AUDIT)
    if run_path(str(D/"audit.py"))["audit"]()!=original:
        raise ValueError("First check changed")
    module=run_path(str(D/"interpret.py"))
    decode=module["decode"]
    receipt=decode(fixed(D.parent/"dataset/Receipt.json",RECEIPT))
    assert receipt["aggregate_complete"] is True and not receipt["discrepancies"]
    assert receipt["cycles"]==list(range(17738,17750))
    assert receipt["sequence"]["first_count"]==1 and not receipt["sequence"]["missing"]
    pins=module["OLD"]["PINS"]
    assert receipt["source_schema"]["observer"]==pins["operator/observe.py"]
    assert receipt["files"]["First.json"]==pins["operator/First.json"]
    packet={}
    for cycle in receipt["cycles"]:
        label=f"screens/{cycle}.json"
        packet[cycle]=decode(fixed(LIVE/"operator"/label,receipt["files"][label]))
    result=module["interpret"](packet)
    totals=result["observed_totals"]
    source=receipt["totals"]
    assert totals["n"]==source["candidates"]==source["reference"]==31
    assert all(totals[k]==source[k] for k in ("matched","approved","entered"))
    assert totals["matched"]==totals["n"] and not result["unknown_or_unmatched"]
    assert result["first_overlap"] and not result["screen_gaps"]
    assert result["technical_passes"]==[0,12] and result["later_passes"]==[0,11]
    assert result["possible_joint_rows"]==[0,0] and totals["preliminary"]==0
    assert (result["milestone"],result["fresh_sales"])==([1,4],[0,100])

    roles=("MIGRATION","RUG_GUARD","MACRO_CHIEF")
    yes={k:sum(item["row_counts"][k] for item in packet.values()) for k in roles}
    assert tuple(yes.values())==(28,9,0)
    assert sum(item["counts"]["reports"] for item in packet.values())==source["reports"]==30
    assert sum(item["counts"]["requested"] for item in packet.values())==source["requested"]==9
    assert source["failed"]==9 and source["complete"]==0 and source["skipped"]==22
    label_totals=Counter()
    for item in packet.values():
        label_totals.update(item["label_totals"])
    assert label_totals=={"safety":21,"recency":1,"entry_split_refused":9}
    counts=Counter(s["gate"] for s in result["projected_rows"])
    assert counts=={"no_checks":4,"partial_reports":1,"no_pair":7}
    assert sum(row["row_counts"]["ballots"] for row in packet.values())==source["ballots"]==372
    assert not receipt["individual_identities_recomputed"]
    assert not receipt["sequence"]["generation_independently_proven"]
    assert not any(totals[k] for k in ("approved","entered","risk_yes","preliminary","fresh_rows","pair_50"))
    result.update(
        dataset_receipt=RECEIPT, affirmative_votes=yes, reader_requests=source["requested"],
        reader_failures=source["failed"], completed_pairs=source["complete"],
        reason_counts=dict(label_totals),technical_states=dict(counts), reports=source["reports"],
        ballots=source["ballots"], candidate_identity_recomputed=False,
        run_continuity_independently_established=False,
        ruling="No recorded Macro Chief YES on any of the 31 matched rows. No first qualifying row exists in this projection.",
        order="Publication order is known. Per-candidate rejection order and original evidence are not retained.",
        no_causal_claim=True)

    controls=run_path(str(D/"controls/closing.py"))["proof"]()
    critic=run_path(str(D/"critic/closing.py"))["proof"]()
    for small,large in zip(controls["per_cycle"],result["projected_rows"],strict=True):
        large["complete"]=packet[large["cycle"]]["counts"]["complete"]
        assert all(v==large[k] for k,v in small.items())
    assert controls["safety_omission_cycles"]==[17743] and not controls["unassessable_slots"]
    assert all(critic["counts"][k]==yes[k] for k in roles)
    assert critic["labels"]==label_totals
    assert critic["count_only_rug_yes_and_split_refusal"]==[2,9] and not critic["official_credit"]
    result["count_only_rug_yes_and_split_refusal"]=critic["count_only_rug_yes_and_split_refusal"]
    coded=module["OLD"]["encode"]
    release=coded(result)
    for link in re.findall(r"\]\(([^)]+)\)", (D/"Review.md").read_text(encoding="utf-8")):
        location=(D/link).resolve()
        if not location.is_relative_to(D.parent) or (location!=D/"Result.json" and not location.is_file()):
            raise ValueError("Unresolved research link")
    files=("verify.py","controls/closing.py","critic/closing.py","Review.md","integration/VerifyFirst.txt")
    seal=dict(dataset_receipt_sha256=RECEIPT,audit_sha256=AUDIT,
        result_sha256=sha256(release).hexdigest(),technical=[0,12],
        controls_final_checks=controls["checks"],critic_final_checks=critic["checks"],
        files={s:sha256((D/s).read_bytes()).hexdigest() for s in files},
        scope="Retained summaries and independent synthetic challenges. Original rows unavailable.",
        live_authority=False,verified_trades=0,credit_added=0)
    return {"Result.json":release,"Proof.json":coded(seal)}


if __name__=="__main__":
    for file,expected in checked().items():
        if (D/file).read_bytes()!=expected:
            raise ValueError("Changed report "+file)
    print("12 cycles, 31 matched reference rows, no Macro Chief YES. Market 1/4, new sales 0/100.")
