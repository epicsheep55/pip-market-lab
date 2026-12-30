"""Read-only bound check on the twelve sealed public screens."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
RECEIPT = "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"
WITNESS = "33a1eb606806e231fe7a88ba4b8725d4964ee52f5287fc259773d3728a61aff8"


def checked(path, pin):
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("evidence changed " + path.name)
    return data


def bound_receipt():
    packet = json.loads(checked(BASE / "field/dataset/Receipt.json", RECEIPT))
    checked(HERE / "overlap.py", WITNESS)
    upper = runpy.run_path(str(HERE / "overlap.py"))["upper"]
    expected = list(range(17738, 17750))
    assert packet["cycles"] == expected and packet["before"] == expected[0] - 1
    assert packet["sequence"]["first_count"] == 1 and packet["scope"] == "final"
    assert packet["aggregate_complete"] and packet["discrepancies"] == []
    assert packet["source_schema"]["observer"] == "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d"
    fields = ["candidates", "requested", "complete", "cost_veto", "pair_50", "fresh_rows", "upper"]
    totals, rows = Counter(), []
    for cycle in expected:
        name = f"screens/{cycle}.json"
        obj = json.loads(checked(BASE / "operator" / name, packet["files"][name]))
        assert obj["cycle"] == cycle
        c = obj["counts"]
        if type(obj.get("row_counts")) is not dict:
            raise ValueError("missing counter section")
        hits = Counter(obj["row_counts"])
        values = {k: c[k] for k in fields[:3]}
        values.update({k: hits[k] for k in fields[3:6]})
        # Independently count how many positive integer ranks satisfy all four ceilings.
        ranks = range(1, c["complete"] + 1)
        limit = sum(all(hits[k] >= rank for k in fields[3:6]) for rank in ranks)
        if limit != upper(obj):
            raise ValueError("bound discrepancy at " + str(cycle))
        values["upper"] = limit
        rows.append([cycle] + [values[k] for k in fields])
        totals.update(values)
    for key in fields[:3]:
        assert totals[key] == packet["totals"][key]
    return {"packet_sha256": RECEIPT, "helper_sha256": WITNESS,
            "columns": ["cycle"] + fields, "screens": rows, "totals": dict(totals),
            "documented_fresh_half_usdc_gas_only_range": [0, totals["upper"]],
            "unquoted_gas_only_rejections": None, "actual_network_fees": None,
            "note": "Only increments absent from a present row_counts default to zero. "
                    "No completed quote supports a gas-only counterfactual. "
                    "First cycle included once. No inference about unquoted rows."}


if __name__ == "__main__":
    evidence = bound_receipt()
    if evidence != json.loads((HERE / "Screens.json").read_bytes()):
        raise SystemExit("bound receipt changed")
    print("PASS", len(evidence["screens"]), "screens", evidence["totals"])
