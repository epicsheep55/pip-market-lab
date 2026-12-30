"""PIP-94. Reproduce both versions on one consistent and 187 adverse abstract cases."""
from collections import Counter
from dataclasses import fields
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check
import model
import model_v2


PINNED = {
    "Plan.md": "2434bada0a6cf96d64e9dcf2af73e9ceed31592152f05f4289ee0bd9326c77b5",
    "Plan-v2.md": "84799d625c53d6e8cc894766d676fd65601cce5c1981463213c1e29cc51f1a10",
    "model.py": "8e57d8886c32197a81cbf79c7e3cfab22d52f9ae25449ffbb087356feee9a38d",
    "check.py": "a01347a414d1f05bc93375ec7ca06bca1e68b1da0974b377191007ddc03bbbc0",
    "Evidence-v1.json": "d3ae5bf2abbfdf91414f43ab001acf5da4ecf4a1250b80889db91d3b510eaa56",
}


def malformed(values):
    # Synthetic object state only. Ordinary construction already requires every field.
    record = object.__new__(model.IndependentChecks)
    vars(record).update(values)
    return record


def all_cases():
    yield from check.cases()
    _, facts, complete = next(check.cases())
    for field in fields(complete):
        values = check.without(vars(complete), field.name)
        yield "amendment.missing_" + field.name, facts, malformed(values)
    extra = dict(vars(complete), unknown=True)
    yield "amendment.extra", facts, malformed(extra)
    yield "amendment.empty", facts, malformed({})
    yield "amendment.replaced", facts, malformed(check.without(extra, "result_complete"))


def main():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Python 3.12 with assertions required")
    if sys.argv[1:] not in ([], ["--record"]):
        raise RuntimeError("Unexpected arguments")
    for name, sha in PINNED.items():
        assert check.digest(HERE / name) == sha, name
    original = json.loads((HERE / "Evidence-v1.json").read_bytes())["results"]
    before, revised, failures, unsupported = {}, {}, [], []
    for name, facts, prerequisites in all_cases():
        assert name not in revised
        expected = "observation" if name == "control.one_consistent_report" else "inconclusive"
        for label, module, outcomes in (("v1", model, before), ("v2", model_v2, revised)):
            try:
                answer = module.describe(facts, prerequisites)
                assert answer.decision == "refused"
                assert answer.detail in (model.OBSERVED, model.INCONCLUSIVE)
                outcomes[name] = "observation" if answer.detail == model.OBSERVED else "inconclusive"
            except Exception as exc:
                failures.append([label, name, type(exc).__name__])
                outcomes[name] = "error"
        if before[name] != expected:
            unsupported.append(name)
        if name in original and before[name] != original[name]:
            failures.append(["v1 drift", name])
        if revised[name] != expected:
            failures.append(["v2 mismatch", name])
    if len(revised) != 188 or not original.keys() <= revised.keys() or len(unsupported) != 16:
        failures.append(["unexpected case count"])
    record = {
        "inputs": PINNED,
        "sha256": {n: check.digest(HERE / n) for n in ("model_v2.py", "check_v2.py")},
        "prior_unsupported_observations": unsupported,
        "decision": "all refused" if not failures else "model failure",
        "scope": "Pure symbolic evidence only. No wire decoding, real trace or payment verification.",
        "v1_counts_including_new_cases": dict(Counter(before.values())),
        "v2_counts": dict(Counter(revised.values())),
        "v2_case_results": revised, "failures": failures, "text": model.OBSERVED,
    }
    encoded = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode()
    path = HERE / ("Failure-v2.json" if failures else "Evidence-v2.json")
    if sys.argv[1:] and not path.exists():
        with path.open("xb") as file:
            file.write(encoded)
    assert path.read_bytes() == encoded, "Drift. Preserve existing receipts"
    print(path.name, record["v2_counts"], "previous unsupported", len(unsupported), check.digest(path))
    assert not failures, failures


if __name__ == "__main__":
    main()
