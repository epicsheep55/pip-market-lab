"""Generate synthetic examples only. No sample, observation or forecast.

Run Python 3.12 -B -I -S fixtures.py to reproduce files in synthetic/.
Use runpy.run_path to access cases(), challenges() and check(data, html).
"""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
_audit = run_path(str(HERE / "verify.py"))
check, counts = _audit["check"], _audit["counts"]


def _minimum(raw):
    return raw - raw * 74 // 10_000


def _screen(state, *specs):
    # Each "+" marks one assigned slot, independent of outcome or request count.
    slots = []
    for index, spec in enumerate(specs, 1):
        stage, reason = spec.removeprefix("+").split(":")
        slots.append(dict(slot=index, assigned=spec.startswith("+"), stage=stage, reason=reason,
                          minimum=_minimum(_minimum(600_000)) if stage == "verified" else None))
    return dict(state=state, slots=slots)


def _case(closure, *screens):
    tail = "empty" if closure == "complete" else "missing"
    return dict(source="synthetic", closure=closure, positions=[
        dict(position=i + 1, **(screens[i] if i < len(screens) else _screen(tail))) for i in range(12)])


def cases():
    """Fresh independent records. Every one has all twelve original positions."""
    return {
        "preflight": _case("preflight"),
        "interrupted": _case("interrupted",
            _screen("full", "screen:safety", "screen:migration", "+entry:refused"),
            _screen("partial", "+timing:deadline", "repeat:repeat"),
            _screen("interrupted", "+missing:unsent", "missing:absent")),
        "zero": _case("complete",
            _screen("full", "screen:safety", "screen:migration", "screen:macro"),
            _screen("partial", "screen:unknown", "repeat:repeat", "size:below_floor"),
            _screen("partial", "size:no_plan", "size:unsupported", "repeat:repeat"),
            _screen("full", "timing:deadline", "timing:expired", "timing:timeout")),
        "mixed": _case("complete",
            _screen("full", "+verified:matched", "+entry:refused", "screen:safety"),
            _screen("partial", "repeat:repeat", "+review:late", "+reverse:impact"),
            _screen("full", "+timing:expired", "+missing:unsent", "screen:unknown"),
            _screen("partial", "timing:timeout", "size:below_floor", "+review:mismatch"),
            _screen("full", "repeat:repeat", "repeat:repeat", "screen:macro")),
        "positive": _case("complete",
            _screen("full", "+verified:matched", "screen:safety", "size:no_plan"),
            _screen("partial", "repeat:repeat")),
        "no_pair": _case("complete",
            _screen("full", "+entry:refused", "+entry:transport", "+entry:impact"),
            _screen("partial", "+reverse:refused", "+reverse:transport", "+reverse:impact"),
            _screen("full", "+review:mismatch", "+review:unverified", "+review:late"),
            _screen("partial", "+timing:deadline", "+timing:expired", "+timing:timeout"),
            _screen("partial", "+missing:unsent", "+missing:absent")),
        "boundary": _case("interrupted",
            _screen("partial", "+verified:matched", "+missing:absent", "missing:absent"),
            _screen("partial"),
            _screen("full", "timing:expired", "+timing:expired", "repeat:repeat")),
    }


def challenges():
    """Malformed synthetic records for refusal testing. Never include in cases()."""
    examples = cases()
    bad = {}
    for name, changes in (
            ("unassigned_pair", {"assigned": False}),
            ("missing_minimum", {"minimum": None}),
            ("wrong_minimum", {"minimum": 591152}),
            ("boolean_minimum", {"minimum": True}),
            ("numeric_assignment", {"assigned": 1}),
            ("refused_with_minimum", {"stage": "entry", "reason": "refused"}),
            ("assigned_repeat", {"stage": "repeat", "reason": "repeat", "minimum": None}),
            ("unmatched", {"reason": "unverified"})):
        bad[name] = deepcopy(examples["positive"])
        bad[name]["positions"][0]["slots"][0].update(changes)
    bad["lost_position"] = deepcopy(examples["interrupted"])
    bad["lost_position"]["positions"].pop()
    bad["resumed_after_gap"] = deepcopy(examples["boundary"])
    bad["resumed_after_gap"]["positions"][5]["state"] = "full"
    bad["complete_with_missing"] = deepcopy(examples["preflight"])
    bad["complete_with_missing"]["closure"] = "complete"
    return bad


if __name__ == "__main__":
    for group, records in (("inputs", cases()), ("reject", challenges())):
        folder = HERE / "synthetic" / group
        folder.mkdir(exist_ok=True, parents=True)
        for name, record in records.items():
            assert record["source"] == "synthetic"
            raw = (json.dumps(record, indent=2) + "\n").encode()
            file = folder / f"{name}.json"
            file.write_bytes(raw)
            assert json.loads(file.read_bytes()) == record
            if group == "inputs":
                print(name, counts(record))
        print(group, len(records))
