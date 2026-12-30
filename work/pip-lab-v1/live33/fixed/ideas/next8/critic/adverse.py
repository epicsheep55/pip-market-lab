"""Synthetic only. Never open the archived rows in the mapper tests."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
LEAD = HERE.parent / "lead" / "project.py"


class Once:
    def __init__(self, rows):
        self.rows = rows
        self.used = False

    def __iter__(self):
        if self.used:
            raise AssertionError("Reader requested a second pass")
        self.used = True
        return iter(self.rows)


def check(project, fixture):
    evidence = {}

    def run(name, rows, expected, groups=None):
        stream = Once(deepcopy(rows))
        out = project(stream)
        found = [r["joint"] for r in out["rows"]]
        if (not stream.used or len(found) != len(expected)
                or any(a is not b for a, b in zip(found, expected))):
            raise AssertionError((name, found, expected))
        for group, target in (groups or {}).items():
            summary = out["summary"][group]
            actual = tuple(summary[k] for k in ("rows", "assets", "markets", "joint"))
            if actual != target or any(type(n) is not int for n in actual):
                raise AssertionError((name, group, actual, target))
        evidence[name] = found

    def refuse(name, row, allowed=()):
        try:
            out = project(Once([deepcopy(row)]))
        except ValueError:
            evidence[name] = "refused"
            return
        values = [r["joint"] for r in out["rows"]]
        if (len(values) != 1 or not any(values[0] is x for x in allowed)
                or out["summary"]["all"]["joint"] != 0):
            raise AssertionError((name, values))
        evidence[name] = "unknown" if values[0] is None else "negative"

    a, b = fixture(i=0), fixture(i=1)
    if not (a["asset"] == b["asset"] and a["pool"] == b["pool"]
            and a["cycle"] < b["cycle"]):
        raise AssertionError("Expected distinct reviews of the same market")
    run("repeat", [a, b], [True, True],
        {"all": (2, 1, 1, 2), "400000": (2, 1, 1, 2)})
    flat = deepcopy(a)
    flat["chart"].update(closes=[1., 1., 1.], change_5m=0.)
    denied = deepcopy(b)
    denial, = [pair for pair in denied["ballots"] if pair[0] == "MACRO_CHIEF"]
    denial[1] = "NO"
    denied["veto"] = True
    run("split_evidence", [flat, denied], [False, False],
        {"all": (2, 1, 1, 0), "400000": (2, 1, 1, 0)})
    also_flat = deepcopy(denied)
    also_flat["chart"].update(closes=[1., 1., 1.], change_5m=0.)
    run("identical_margins_joined", [a, also_flat], [True, False],
        {"all": (2, 1, 1, 1), "400000": (2, 1, 1, 1)})

    other = fixture(i=1, size=600000)
    run("two_sizes", [a, other], [True, True],
        {"all": (2, 1, 1, 2), "400000": (1, 1, 1, 1), "600000": (1, 1, 1, 1)})
    run("one_asset_two_pools", [a, fixture(i=1, asset=1, pool=2)], [True, True],
        {"all": (2, 1, 2, 2), "400000": (2, 1, 2, 2)})
    run("new_asset_pool", [a, fixture(i=1, asset=2, pool=2)], [True, True],
        {"all": (2, 2, 2, 2), "400000": (2, 2, 2, 2)})
    run("contradictory_veto", [dict(a, veto=True)], [False], {"all": (1, 1, 1, 0)})
    run("row_fault", [dict(a, faults=["synthetic failure"])], [False], {"all": (1, 1, 1, 0)})
    run("not_current", [dict(a, fresh=False)], [None], {"all": (1, 1, 1, 0)})
    refuse("missing_freshness", {k: v for k, v in a.items() if k != "fresh"}, (None,))
    refuse("missing_veto", {k: v for k, v in a.items() if k != "veto"}, (None,))
    for field in ("principal", "quote_size"):
        refuse("other_" + field, dict(a, **{field: 600000}), (False, None))
    swapped = [dict(a, quote_size=600000), dict(other, quote_size=400000)]
    try:
        out = project(Once(swapped))
    except ValueError:
        evidence["swapped_sizes"] = "refused"
    else:
        if (len(out["rows"]) != 2 or any(r["joint"] is not False and r["joint"] is not None
                                        for r in out["rows"]) or out["summary"]["all"]["joint"]):
            raise AssertionError("Matched prices across distinct reviews")
        evidence["swapped_sizes"] = "no_match"
    for role in ("RUG_GUARD", "MACRO_CHIEF", "MIGRATION"):
        missing = [p for p in a["ballots"] if p[0] != role]
        refuse("missing_" + role, dict(a, ballots=missing), (None,))
        refuse("duplicate_replacing_" + role, dict(a, ballots=missing + [missing[0]]), (None,))
    refuse("missing_chart", dict(a, chart=None), (None,))
    refuse("bool_index", dict(a, i=False))
    refuse("float_amount", dict(a, principal=400000.0))
    for name, records in (("duplicate_identity", [a, a]), ("reversed", [b, a]),
                          ("duplicate_cycle_asset", [a, dict(b, pool=2, cycle=a["cycle"])])):
        try:
            project(Once(deepcopy(records)))
        except ValueError:
            evidence[name] = "refused"
        else:
            raise AssertionError(name)
    return {"synthetic": True, "count": len(evidence), "tests": evidence}


def run():
    digest = sha256(LEAD.read_bytes()).hexdigest()
    api = run_path(str(LEAD))
    return dict(source_sha256=digest, **check(api["project"], api["fixture"]))


def verify():
    saved = json.loads((HERE / "Adverse.json").read_bytes())
    if sha256(LEAD.read_bytes()).hexdigest() != saved["source_sha256"]:
        raise AssertionError("Mapper changed")
    if saved != run():
        raise AssertionError("Challenge discrepancy")
    return saved


if __name__ == "__main__":
    print(verify()["count"], "synthetic challenges passed")
