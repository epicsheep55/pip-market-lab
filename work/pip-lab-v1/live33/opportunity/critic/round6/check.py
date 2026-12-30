"""Count recovered leads after selection. No identities or prices leave the calculation."""
import ast
from copy import deepcopy
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PATH = HERE.parent / "round5/check.py"
STEPS = ("pool", "after_repeat_filter", "shortlist", "after_weak_rotation", "final")
FUNCTIONS = ("_rotate", "_shortlist", "rotate_weak_lead", "rotate_warned_lead")


def require(test, message):
    if not test:
        raise ValueError(message)


def counts(total, recovered, trace):
    """Accept only one scan's ephemeral pool positions. Return integer totals only."""
    require(type(total) is int and total >= 0, "invalid starting population")
    require(type(trace) is dict and all(type(k) is str for k in trace) and
            set(trace) == set(FUNCTIONS), "missing boundary")

    def indices(seq):
        require(type(seq) in (tuple, list) and all(type(i) is int and 0 <= i < total for i in seq),
                "invalid local position")
        values = set(seq)
        require(len(values) == len(seq), "duplicated local position")
        return values

    cohort = indices(recovered)
    stages = [indices(trace[key]) for key in FUNCTIONS]
    filtered, chosen, weak, final = stages
    require(chosen <= filtered and len(chosen) <= 6, "invalid shortlist")
    require(len(chosen) == len(weak) == len(final) and len(weak - chosen) <= 1
            and len(final - weak) <= 1, "invalid replacement")
    require(weak == chosen or weak == final, "two replacement paths")
    result = {"pool": dict(total=total, recovered=len(cohort), lost=0, returned=0)}
    previous = cohort
    for name, current in zip(STEPS[1:], stages, strict=True):
        present = cohort & current
        lost, returned = len(previous - present), len(present - previous)
        require(len(previous) - lost + returned == len(present), "cohort mismatch")
        result[name] = dict(total=len(current), recovered=len(present), lost=lost, returned=returned)
        previous = present
    return result


def original_case():
    # Expose the earlier nested fixture without editing it or rerunning unrelated cases.
    env = runpy.run_path(str(PATH))
    source = ast.parse(PATH.read_text(encoding="utf-8-sig"))
    test, = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "check"]
    index, = [i for i, n in enumerate(test.body) if isinstance(n, ast.FunctionDef) and n.name == "case"]
    test.body = test.body[:index + 1] + [ast.Return(ast.Name(id="case", ctx=ast.Load()))]
    module = ast.fix_missing_locations(ast.Module(body=[test], type_ignores=[]))
    exec(compile(module, "<previous selection fixture>", "exec"), env)
    return env["check"]()


def check():
    case = original_case()
    release = {}
    for label, warning in (("lead_warning", 0), ("peer_warning", 1)):
        baseline = case(warned=warning)
        frozen = case(warned=warning, newer=False)
        observed = case(warned=warning)
        before = deepcopy(observed)
        trace, rotations, _ = observed
        # The earlier test changes only the target timestamp. This identifies
        # the recovered cohort in these particular fixtures, without rescanning.
        cohort = tuple(i for i in trace["_rotate"] if i not in frozen[0]["_rotate"])
        require(len(cohort) == 1 and rotations == 1, "fixture premise")
        record = release[label] = counts(4, cohort, trace)
        require(observed == before == baseline == case(warned=warning), "selection mutated")
        require(tuple(r["total"] for r in record.values()) == (4, 4, 3, 3, 3), "batch drift")
        require(all(r["recovered"] == 1 and r["lost"] == r["returned"] == 0
                    for name, r in record.items() if name != "final"), "early loss")
        require(all(set(r) == {"total", "recovered", "lost", "returned"} and
                    all(type(n) is int and n >= 0 for n in r.values()) for r in record.values()),
                "output must contain counts only")
    require(release["lead_warning"]["final"] == dict(total=3, recovered=0, lost=1, returned=0)
            and release["peer_warning"]["final"] == dict(total=3, recovered=1, lost=0, returned=0),
            "final membership lost")
    # Arithmetic-only controls for a returning member, duplicates, unknown
    # ordinals, count amplification and accidental inclusion of text fields.
    control = dict(zip(FUNCTIONS, [(0, 1, 2, 3), (1, 2, 3), (1, 2, 3), (0, 2, 3)], strict=True))
    moved = counts(4, (0, 1), control)
    require(moved["final"] == dict(total=3, recovered=1, lost=1, returned=1), "offsetting movements")
    for invalid in [(0, 0, 2), (4, 1, 2), (True, 1, 2), ("label", 1, 2), (0, 1, 2, 3)]:
        try:
            counts(4, (0,), control | {"rotate_warned_lead": invalid})
        except ValueError:
            continue
        raise ValueError("invalid boundary accepted")
    return release


if __name__ == "__main__":
    print(check())
