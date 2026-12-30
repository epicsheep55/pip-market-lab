"""Classify one change without updating the earlier feed, review or decisions."""
from hashlib import sha256
from pathlib import Path


def _helper(folder, pin, function):
    path = Path(__file__).resolve().parents[2] / "round49" / folder / "audit.py"
    if path.resolve() != path:
        raise ValueError("unexpected helper location")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("PIP-398 helper changed")
    namespace = {"__name__": "prior_" + folder}
    exec(compile(raw, str(path), "exec"), namespace)
    return namespace[function]


_age = _helper("months", "bd2ff1c1e88490185fa999f68f2cf7cf0306307010e6e3d9d4ff964ff984a839", "age")
_flags = _helper("status", "f923723e8a9e919510203c810e18ceb5c6354e0cbc7af86ad97addcc0f230fc1", "flags")


def _status(row):
    state = _flags(row, _age(row))
    return dict(unknown=state["unknown"] or not state["verified"],
                usable=state["usable"], approved=state["approved"])


def _quiet_veto(row, state):
    return row["veto"] and not (state["unknown"] or state["usable"] or state["approved"])


def classify(previous, row, changed, size_switch):
    """Use the original change list and previous visit on this exact size track.

    Rebuilding the complete feed and validating previous indices, change lists
    and size switches remain upstream. Gap markers are independent of kind.
    """
    if type(size_switch) is not bool or type(changed) not in (list, tuple):
        raise ValueError("expected an explicit switch flag and ordered changes")
    if any(type(k) is not str or not k for k in changed):
        raise ValueError("invalid changed field")
    current = _status(row)
    if previous is None:
        kind = "first"
    elif current["unknown"]:
        kind = "unverified"
    elif size_switch:
        kind = "material"
    elif not changed:
        kind = "unchanged"
    elif (tuple(changed) == ("migration_at",)
          and _quiet_veto(row, current) and _quiet_veto(previous, _status(previous))
          and row["migration_at"] > previous["migration_at"]):
        kind = "refresh"
    else:
        kind = "material"
    return dict(kind=kind, **current)
