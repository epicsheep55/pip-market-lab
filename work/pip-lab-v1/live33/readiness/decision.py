"""Count fixed positions only. No monitoring, storage or settings."""
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
LIVE = HERE.parent
PRIOR = LIVE/"evidence50"/"Result.json"
GATE = LIVE/"evidence_gate"/"gate.py"
if sha256(PRIOR.read_bytes()).hexdigest() != "b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6":
    raise ValueError("Market criteria changed")
if sha256(GATE.read_bytes()).hexdigest() != "4e1f6fb70cc85fe2527f1a83d2004cd5bfb935ef5c655ae612aca847662a88c9":
    raise ValueError("Technical rule changed")
assess = run_path(str(GATE))["assess"]
preserve = run_path(str(HERE/"controls"/"sequence.py"))["preserve"]


def freeze_first(first):
    """Compare normalized values. Only the operator can attest timing and cycle identity."""
    return sha256(dumps(first,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()


def summarize(slots, frozen_first):
    summary = preserve(slots)
    if type(frozen_first) is not str or freeze_first(slots[0]) != frozen_first:
        raise ValueError("First position changed or missing prior comparison")
    states = summary["states"]
    if (len(states)!=12 or summary["first"]!=states[0] or
            summary["passes"]!=states.count("pass") or
            sum(summary[k] for k in ("observed","zero_candidates","empty","missing","invalid"))!=12):
        raise ValueError("Inconsistent slot counts")
    details = []
    for slot,state in zip(slots,states):
        if slot["kind"] in ("observed","zero_candidates"):
            exam = assess(slot["batch"])
            if state!=exam["state"]:
                raise ValueError("Inconsistent technical label")
            item = exam["comparison"]
            details.append(dict(slot=slot["slot"],state=state,reports=item["reports"],
                                requested=item["requested"],complete=item["complete"],
                                fresh=exam["fresh"],blocks=exam["blocks"]))
        else:
            details.append(dict(slot=slot["slot"],state=state,reports=None,
                                requested=None,complete=None,fresh=None,blocks=[state]))
    score = loads(PRIOR.read_bytes())["score"]
    return dict(first=details[0], first_included=True, all_12=[states.count("pass"),12],
                slots_2_to_12=[states[1:].count("pass"),11], slots=details,
                populations={key:summary[key] for key in
                             ("observed","zero_candidates","empty","missing","invalid")},
                same_row_evidence="unestablished",eligibility="unestablished",patch_effect="unknown",
                prior_market=score[0],prior_sales=score[3],added_sales=0,credit_added=0,live_authority=False)
