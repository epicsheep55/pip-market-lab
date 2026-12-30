"""Static dependencies for a single example, with check 1 already established."""
import ast
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
GATE = "evidence/round35/gate.py"
REVIEW = "evidence/round35/Review.md"
SOURCES = {
    GATE: "3e0abedbdac9b2461859f3b84b563435ba97c65ba4cee5823727a136f2ec19a6",
    REVIEW: "cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4",
}


def _read(path):
    raw = (ROOT / path).read_bytes()
    if sha256(raw).hexdigest() != SOURCES[path]:
        raise ValueError("changed source " + path)
    return raw


def _groups(raw):
    literals = [node.value for node in ast.parse(raw).body
                if isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "_GROUPS"]
    if len(literals) != 1:
        raise ValueError("expected one literal _GROUPS assignment")
    groups = ast.literal_eval(literals[0])
    if (type(groups) is not tuple or len(groups) != 3
            or any(type(group) is not tuple or not group for group in groups)
            or any(type(key) is not str or not key for group in groups for key in group)):
        raise ValueError("invalid evidence groups")
    fields = sum(groups, ())
    if len(set(fields)) != len(fields) or "macro_chief" not in groups[0]:
        raise ValueError("ambiguous field ownership")
    return groups


def _graph(groups):
    # Model the branch where Macro needs diagnostics. The Macro vote remains
    # a distinct required field. A diagnostic supplies no vote or pair credit.
    return {
        "check_1": (),
        "diagnostic_pricing": (),
        "macro_chief": ("diagnostic_pricing",),
        "discovery_review": groups[0],
        "price_review": groups[1],
        "cost_acceptance": ("price_review", *groups[2]),
        "check_2": ("check_1", "discovery_review"),
        "check_3": ("check_2", "price_review"),
        "check_4": ("check_3", "cost_acceptance"),
    }


def _cycle_if_added(graph, step, prerequisite):
    changed = {**graph, step: (*graph[step], prerequisite)}
    try:
        list(TopologicalSorter(changed).static_order())
    except CycleError as error:
        return error.args[1]
    raise ValueError("missing expected cycle")


def _available(graph, order, fields, supplied):
    ready = set()
    for step in order:
        if (step not in fields or step in supplied) and ready.issuperset(graph.get(step, ())):
            ready.add(step)
    return ready


def proof():
    _read(REVIEW)  # Pins the baseline and quote-dependent branch description.
    groups = _groups(_read(GATE))
    fields = sum(groups, ())
    graph = _graph(groups)
    order = list(TopologicalSorter(graph).static_order())
    cuts = {str(n): list(sum(groups[:n-1], ())) for n in range(1, 5)}
    blocked = {}
    for missing in fields:
        ready = _available(graph, order, fields, set(fields) - {missing})
        affected = [n for n in range(1, 5) if "check_" + str(n) not in ready]
        if affected != [int(n) for n, required in cuts.items() if missing in required]:
            raise ValueError("unexpected omission effect for " + missing)
        blocked[missing] = affected
    for n, required in cuts.items():
        ready = _available(graph, order, fields, required)
        if [i for i in range(1, 5) if "check_" + str(i) in ready] != list(range(1, int(n)+1)):
            raise ValueError("unexpected cumulative cut " + n)
    return {
        "scope": "Conditional on one linked example and check 1. No submission or credit awarded.",
        "required_fields": cuts,
        "omissions_checked": len(blocked),
        "blocked_checks": blocked,
        "review_prerequisites": {key: list(value) for key, value in graph.items()},
        "order": order,
        "cycles_if_added": {
            "require_macro_before_diagnostics": _cycle_if_added(graph, "diagnostic_pricing", "macro_chief"),
            "require_cost_before_price_review": _cycle_if_added(graph, "price_review", "cost_acceptance"),
        },
    }
