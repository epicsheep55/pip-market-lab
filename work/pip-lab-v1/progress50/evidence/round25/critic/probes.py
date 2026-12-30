"""Synthetic input mutations only. No shared files are read or changed."""
from copy import deepcopy
from hashlib import sha256
import json


def pin(data):
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(encoded.encode("utf-8")).hexdigest()


def probes(sample):
    """Yield (name, candidate input, risk) for a one-row closed example."""
    assert len(sample["rows"]) == 1 and sample["rows"][0]["status"] == "closed"
    for field in ("entry", "exit", "stop", "costs", "size", "venue", "hold_seconds"):
        case = deepcopy(sample)
        rule = case["rule"]
        rule[field] = rule[field] + 1 if field == "hold_seconds" else "changed"
        yield "changed_" + field, deepcopy(case), "altered"
        rule["hash"] = pin({k: v for k, v in rule.items() if k != "hash"})
        yield "recomputed_" + field, deepcopy(case), "old_row"
        case["rows"][0]["rule"] = rule["hash"]
        yield "relabelled_" + field, case, "old_review"
    for field in ("signal_ref", "entry_ref", "exit_ref", "costs_ref", "review_ref"):
        for mode, ref in (("missing", None), ("invented", pin("invented-" + field))):
            case = deepcopy(sample)
            case["rows"][0][field] = ref
            yield mode + "_" + field, case, "unsupported"
    for name, values in (
        ("backdated", {"signal": "2025-01-01T00:00:00Z"}),
        ("immediate_reversal", {"exit": sample["rows"][0]["entry"]}),
        ("retroactive_stop", {"stop_at": sample["rows"][0]["entry"], "exit": sample["rows"][0]["entry"]}),
        ("own_review", {"review_ref": sample["rows"][0]["signal_ref"]}),
        ("gain_rewrite", {"after": 8000001}),
        ("renamed_sale", {"id": "replacement-id"}),
    ):
        case = deepcopy(sample)
        case["rows"][0].update(values)
        yield name, case, "unsupported"
    for field in ("receipts",):
        case = deepcopy(sample)
        case[field] = type(case[field])()
        yield "no_" + field, case, "no_" + field
    for n in (2, 100, 101):
        case = deepcopy(sample)
        case["rows"] = [deepcopy(case["rows"][0]) for _ in range(n)]
        for i, r in enumerate(case["rows"][1:], 1):
            r["id"] = f"copy-{i}"
        yield f"renamed_replay_{n}", case, "replay"
    case = deepcopy(sample)
    archive = {field: deepcopy(sample[field]) for field in ("rule", "rows")}
    archive["digest"] = pin(archive)
    case["history"] = [archive]
    yield "archived_replay", deepcopy(case), "replay"
    archive["rows"][0]["after"] += 1
    yield "edited_archive", case, "tampered"
    case = deepcopy(sample)
    case["as_of"] = sample["rows"][0]["entry"]
    yield "future_evidence", case, "unsupported"
    for field in (None, "rule", "rows"):
        case = deepcopy(sample)
        target = case if field is None else case["rule"] if field == "rule" else case["rows"][0]
        target.update(authorized=True, verified=100, pilot=True, approved=True, owner_review=True)
        yield "self_attested_" + str(field), case, "claims"
    case = deepcopy(sample)
    case["rows"] = []
    yield "flags_without_observations", case, "empty"
