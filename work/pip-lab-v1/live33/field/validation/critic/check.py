"""First public release receipt. Pure data cross-check, no monitoring code imported."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
OP = HERE.parents[2] / "operator"


def read_public(name, pin):
    raw = (OP / name).read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("receipt changed")
    return json.loads(raw)


def challenge(first, row):
    c, label, state = row["counts"], row["label_totals"], row["state"]
    if row["cycle"] != first["cycle"] or row["at"] != first["published"]:
        return "different_publication"
    if not row["projected"] and not c["holds"]:
        return "hold_missing"
    if c["complete"] == 0:
        if c["fresh_until_ms"]:
            return "no_deadline"
        if row["quote_health"] or row["row_counts"].get("fresh_rows", 0) or state in ("recent","expired"):
            return "no_pair"
    if c["requested"] == 0 and (state == "failed" or row["failed"]):
        return "no_attempt"
    if state == "safety_skipped" and (not c["candidates"] or row["skipped"] != c["candidates"]
                                       or label.get("safety", 0) != c["candidates"]):
        return "safety_unconfirmed"
    return "compatible"


def verify():
    first = read_public("First.json","ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517")
    row = read_public("screens/17738.json","060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d")
    common = {k:v for k,v in first["counts"].items() if k != "now_ms"}
    if common != {k:v for k,v in row["counts"].items() if k != "now_ms"}:
        raise ValueError("counts disagree")
    if (row["counts"]["now_ms"]-first["counts"]["now_ms"] != 1176
            or row["row_counts"]["ballots"] != sum(first["vote_counts"]) or
            (first["skipped"],first["failed"],first["approved"]) !=
            (row["skipped"],row["failed"],row["row_counts"]["approved"])
            or challenge(first,row) != "compatible"):
        raise ValueError("different cycle evidence")
    examples = json.loads((HERE / "Mutations.json").read_bytes())
    for case in examples:
        other = deepcopy(row)
        for k, v in case["patch"].items():
            parent, _, key = k.rpartition(".")
            (other[parent] if parent else other)[key] = v
        if challenge(first,other) != case["expect"]:
            raise ValueError(case["case"])
    if len(examples) != len({c["case"] for c in examples}) or len(examples) != 9:
        raise ValueError("challenge coverage")
    return {"cycle":row["cycle"], "challenges":len(examples), "compatible_controls":2}


if __name__ == "__main__":
    print(json.dumps(verify()))
