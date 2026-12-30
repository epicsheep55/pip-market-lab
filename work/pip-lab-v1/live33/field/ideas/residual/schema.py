"""Verify only the public schema, first receipt and prior monitor contract."""
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
PINS = {
    "operator/First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "operator/observe.py": "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
    "cost_shadow/estimate.py": "36b5fa232624465f88a679fa358bd9fda7162b7724c98f5e19a30f571dc9cb31",
}


def source(name):
    raw = (BASE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PINS[name]:
        raise ValueError("Unexpected input " + name)
    return raw.decode("utf-8")


def fields(text):
    return sorted(set(re.findall(r"(?:^|,)\s*([A-Za-z_]\w*)=(?!=)", text)))


def proof():
    # All Python sources remain plain strings. No imports or execution of the observer.
    observer = source("operator/observe.py").splitlines()
    collect = "\n".join(observer[34:63])
    outer = fields("\n".join(observer[74:78]).split("return dict(", 1)[1])
    counts = fields("\n".join(observer[69:73]).split("counts=dict(", 1)[1])
    keys = set(re.findall(r"""result\[['"](\w+)['"]\]""", collect))
    keys.update(re.findall(r'"(\w+)"', observer[49]))
    assert keys == set("ballots approved entered maximum_yes reference unmatched matched "
                       "MIGRATION RUG_GUARD MACRO_CHIEF risk_yes preliminary cost_veto "
                       "pair_50 pair_82 fresh_rows".split())
    assert '5% before rent' in observer[57] and 'MACRO_CHIEF' in observer[57]
    assert 'quote_coverage' in observer[59] and '==500000' in observer[60]
    assert 'result=Counter()' in collect and 'row_counts=dict(result)' in observer[75]
    assert "scans" not in outer and "candidates" not in outer
    shadow = source("cost_shadow/estimate.py").splitlines()
    required = {name: sorted(re.findall(r"'(\w+)'", shadow[i]))
                for name, i in (("mark", 11), ("pair", 12))}
    receipt = json.loads(source("operator/First.json"))
    c = receipt["counts"]
    assert counts == sorted(c) and receipt["cycle"] == 17738
    assert receipt["vote_counts"] == [12] * c["candidates"] and c["candidates"] == 3
    assert c["requested"] == c["complete"] == receipt["failed"] == receipt["approved"] == 0
    assert receipt["skipped"] == receipt["vetoed"] == c["candidates"]
    assert "row_counts" not in receipt and "label_totals" not in receipt
    assert all(not isinstance(value, (list, dict)) for value in c.values())
    assert [key for key, val in receipt.items() if type(val) is list] == ["vote_counts"]
    for required_fields in required.values():
        assert set(required_fields) - set(c) - set(outer)
    return {"sha256": PINS, "first_fields": sorted(receipt), "count_fields": counts,
            "observer_fields": outer, "observer_counter_keys": sorted(keys),
            "normalized_monitor_inputs": required,
            "first": {"cycle": receipt["cycle"], "ballots": sum(receipt["vote_counts"]),
                      "candidates": c["candidates"], "vetoed": receipt["vetoed"],
                      "requested": c["requested"], "complete": c["complete"],
                      "skipped": receipt["skipped"], "cost_veto": None,
                      "gas_only_rejections": None}}


if __name__ == "__main__":
    data = proof()
    if data != json.loads((HERE / "Schema.json").read_text(encoding="ascii")):
        raise SystemExit("Published schema proof mismatch")
    print("PASS", data["first"])
