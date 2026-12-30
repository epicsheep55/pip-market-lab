"""Static dependency check for the branch where Macro evaluates a return quote.

Edges express prerequisites for examining evidence or obtaining a positive vote.
An earlier rejection can occur without a price. No node is evaluated or awarded.
"""
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from pathlib import Path


SOURCES = {
    "steps/diagnosis/Plan.md": "fe196c85e61651edabfcd26d161bfdf08a3e59287ac00e3a16da7f3dd4ecbe6d",
    "steps/impact/Plan.md": "c0613ef7dbe9455097eb8b8f4cafabf8967ba77dba9fcd289858ddc1e281ea8d",
    "evidence/round29/Review.md": "160dc572a50edb3a86a16b4592990c29bc1f739d9ec01b9bfdb1e98396a21ba6",
    "evidence/round31/Review.md": "c6485cd9a974ed10f1f2b8d6f90eda8b91ba80bae6f48675a3fa17b34fac7de8",
}


def _dependencies():
    # Diagnostics cover the whole reference sample, including rejected observations.
    return {
        "watch_observation": [],
        "inspect_prices": ["watch_observation"],
        "usable_reference_pair": ["inspect_prices"],
        "macro_yes": ["usable_reference_pair"],
        "verified_market": ["watch_observation"],
        "migration_yes": ["watch_observation"],
        "rug_guard_yes": ["watch_observation"],
        "no_veto": ["watch_observation"],
        "independent_discovery_review": ["verified_market", "migration_yes", "rug_guard_yes",
                                         "macro_yes", "no_veto"],
        "discovery_credit": ["verified_market", "migration_yes", "rug_guard_yes", "macro_yes",
                             "no_veto", "independent_discovery_review"],
    }


def _check(graph):
    if any(parent not in graph for parents in graph.values() for parent in parents):
        raise ValueError("Undeclared dependency")
    required = {"verified_market", "migration_yes", "rug_guard_yes", "macro_yes", "no_veto",
                "independent_discovery_review"}
    if not required.issubset(graph["discovery_credit"]):
        raise ValueError("Discovery safeguards missing")
    order = list(TopologicalSorter(graph).static_order())
    # Add the proposed gate to a copy so the actual diagnostic remains unchanged.
    blocked = dict(graph, inspect_prices=[*graph["inspect_prices"], "macro_yes"])
    try:
        TopologicalSorter(blocked).prepare()
    except CycleError as exc:
        chain = exc.args[1][:-1]
        i = chain.index("inspect_prices")
        cycle = chain[i:] + chain[:i] + ["inspect_prices"]
        return order, cycle
    raise ValueError("Missing counterexample for the proposed price gate")


def verify() -> dict:
    root = Path(__file__).resolve().parents[3]
    for name, expected in SOURCES.items():
        if sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Changed dependency source " + name)
    graph = _dependencies()
    order, cycle = _check(graph)
    return dict(
        scope="Static prerequisites on the quote-dependent Macro branch only.",
        dependencies=graph, order=order, cycle_if_macro_required_before_pricing=cycle,
        separate_evidence={
            "paper_trial": "An unchanged rule, new signal and independently reconciled timed sale.",
            "costs": "Supported same-quantity prices and itemized expenses for that decision.",
            "live_permission": "Separate owner authority and live safeguards.",
        },
        credit_awarded=False, live_authority=False,
    )
