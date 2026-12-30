"""Compare the frozen eligibility table with the isolated recovery helper."""

import hashlib
import json
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve().parent
TABLE_HASH = "b9170fac9701c7b582f851ac6dc225938d7c63c2d251b64c408361e9b70a068d"
HELPER_HASH = "1a03afc701782fd935441f49492cad496b0e7233ee9608c094fd1d991156e6c9"


def load(path, expected_hash):
    if path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise ValueError("unreviewed change to " + path.name)
    return runpy.run_path(str(path))


def serialize(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def evaluate(ref, helper, folder, case, decision):
    require = ref["require"]
    snapshot = ref["snapshot"]
    record = ref["prepare"](folder, case, helper["capture"])
    ticket_file = folder / "ticket.json"
    ticket = json.loads(ticket_file.read_bytes())
    require((ticket["target"], ticket["pending"]) == (ref["SOURCE"], ref["PENDING"]), "ticket names")
    if case == "ticket_target_changed":
        # Construct a separate well-formed synthetic ticket for a different target.
        # Isolate the path constraint from a damaged serialization or checksum.
        ticket.pop("seal")
        ticket["target"] = record[0]
        ticket["seal"] = hashlib.sha256(serialize(ticket)).hexdigest()
        ticket_file.write_bytes(serialize(ticket))
    baseline = snapshot(folder)
    require(ref["expected"](record, baseline) == decision, "independent preflight " + case)
    observed = helper["assess"](folder)
    require(observed == decision and snapshot(folder) == baseline, "assessment " + case)
    if observed == "hold":
        for operation in ("displace", "recover"):
            result = helper[operation](folder)
            require(result == "hold" and snapshot(folder) == baseline, operation + " " + case)
    else:
        name = "source.dat" if observed == "ready" else "source.pending"
        other = "source.pending" if observed == "ready" else "source.dat"
        action = "displace" if observed == "ready" else "recover"
        next_state = "pending" if observed == "ready" else "ready"
        result = helper[action](folder)
        after = dict(baseline)
        after[other] = after.pop(name)
        require(result == next_state and helper["assess"](folder) == next_state, "transition " + case)
        require(snapshot(folder) == after, "identity, content and ticket " + case)
        if case == "initial":
            require(helper["recover"](folder) == "ready" and snapshot(folder) == baseline,
                    "round trip")
    return observed


def verify():
    ref = load(HERE / "decisions.py", TABLE_HASH)
    helper = load(HERE.parent / "probe.py", HELPER_HASH)
    rows = {}
    for case, decision in ref["TABLE"].items():
        with tempfile.TemporaryDirectory(prefix="oracle-", dir=HERE) as name:
            rows[case] = evaluate(ref, helper, Path(name).resolve(), case, decision)
    capture_blocked = []
    for variant in ("different", "identical"):
        with tempfile.TemporaryDirectory(prefix="guard-", dir=HERE) as name:
            folder = Path(name).resolve()
            ref["prepare"](folder, "pending_occupied_" + variant)
            baseline = ref["snapshot"](folder)
            try:
                helper["capture"](folder)
            except ValueError:
                ref["require"](ref["snapshot"](folder) == baseline, "capture modified fixtures")
                capture_blocked.append(variant)
            else:
                raise ValueError("capture accepted pending occupant")
    return dict(phase="isolated recovery preflight", helper_sha256=HELPER_HASH,
                table_sha256=TABLE_HASH, observed=rows, matched=len(rows),
                holds=sum(row == "hold" for row in rows.values()),
                capture_refusals=capture_blocked, installer_calls=0, restarts=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
