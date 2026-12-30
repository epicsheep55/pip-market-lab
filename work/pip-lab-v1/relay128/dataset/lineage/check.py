"""PIP-444. Check declared provenance only, using exact, case-sensitive IDs.

Every source must have an explicit record, even if its parent list is empty.
The caller must bind IDs to canonical artifacts and supply complete ancestry
and exclusions. A graph cannot reveal omitted edges or undisclosed copies.
"""

import json
from graphlib import TopologicalSorter


def _identifier(value):
    if (type(value) is not str or not value or value != value.strip()
            or not value.isprintable()):
        raise ValueError("expected a nonempty, unpadded, printable identifier")
    return value


def _ids(values):
    if type(values) is not list:
        raise ValueError("expected an identifier list")
    result = {_identifier(value) for value in values}
    if len(result) != len(values):
        raise ValueError("duplicate identifier in list")
    return result


def guard(root, graph, forbidden):
    """Validate the entire DAG. Exclusions apply to root and its ancestry."""
    _identifier(root)
    if type(graph) is not dict:
        raise ValueError("expected a dictionary of ancestor lists")
    blocked = _ids(forbidden)
    dependencies = {_identifier(k): _ids(v) for k, v in graph.items()}
    if root not in dependencies:
        raise ValueError("unknown root")
    for parents in dependencies.values():
        if any(parent not in dependencies for parent in parents):
            raise ValueError("unknown ancestor")

    # Parents precede all descendants. CycleError is a ValueError.
    for artifact in TopologicalSorter(dependencies).static_order():
        if not blocked.isdisjoint(dependencies[artifact]):
            blocked.add(artifact)
    if root in blocked:
        raise ValueError("forbidden root or ancestor")
    return True


def check():
    """Run synthetic controls without loading any artifacts."""
    clean = {"candidate": ["left", "right"], "left": ["source"],
             "right": ["source"], "source": [], "scored": []}
    denied = ["scored", "viewed", "tuning"]
    controls = {
        "shared_clean_source_and_unrelated_blocked_node": ("candidate", clean, denied),
        "declared_leaf": ("source", {"source": []}, []),
    }
    failures = {
        "blocked_root": ("scored", clean, denied),
        "direct": ("candidate", clean, ["right"]),
        "shared_blocked_source": ("candidate", clean, ["source"]),
        "transitive_copy": ("candidate", clean | {"right": ["copy"],
                                                   "copy": ["scored"]}, denied),
        "tuning": ("candidate", clean | {"left": ["tuning"], "tuning": []}, denied),
        "viewed": ("candidate", clean | {"source": ["viewed"], "viewed": []}, denied),
        "cycle": ("candidate", clean | {"source": ["left"]}, denied),
        "self_cycle": ("candidate", {"candidate": ["candidate"]}, []),
        "unknown_root": ("missing", clean, []),
        "unknown_ancestor": ("candidate", clean | {"source": ["missing"]}, []),
        "malformed_graph": ("candidate", [], denied),
        "blank_root": ("", {"": []}, []),
        "invalid_key": ("candidate", clean | {True: []}, []),
        "string_parents": ("candidate", clean | {"right": "source"}, []),
        "invalid_parent": ("candidate", clean | {"right": [[]]}, []),
        "duplicate_parent": ("candidate", clean | {"right": ["source", "source"]}, []),
        "string_exclusions": ("candidate", clean, "scored"),
        "padded_exclusion": ("candidate", clean, ["source "]),
        "empty_exclusion_id": ("candidate", clean, [""]),
        "duplicate_exclusion": ("candidate", clean, ["scored", "scored"]),
    }
    for name, args in controls.items():
        if guard(*args) is not True:
            raise AssertionError(f"valid lineage rejected: {name}")
    for name, args in failures.items():
        try:
            guard(*args)
        except ValueError:
            continue
        raise AssertionError(f"invalid lineage accepted: {name}")
    return {"synthetic": True, "accepted": list(controls), "rejected": list(failures)}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
