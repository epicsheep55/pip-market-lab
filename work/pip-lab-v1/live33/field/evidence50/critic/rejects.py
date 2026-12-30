"""Fictional count collisions only. No claim about any observed cycle."""
from typing import NamedTuple


class Example(NamedTuple):
    label: str
    preliminary: bool
    pair_50: bool


def project(rows):
    # Compare the same matched anonymous reviews under permutations or
    # renaming. Every example is reference-only, with 12 ballots and
    # zero approved entries. No raw market or price records are supplied.
    n = len(rows)
    early = sum(r.preliminary for r in rows)
    pairs = sum(r.pair_50 for r in rows)
    return dict(candidates=n, requested=n, complete=pairs, failed=n-pairs, skipped=0,
                row_counts=dict(matched=n, ballots=12*n, reference=n, maximum_yes=6,
                                approved=0, entered=0, MIGRATION=early, RUG_GUARD=early,
                                MACRO_CHIEF=early, risk_yes=early, preliminary=early,
                                pair_50=pairs, pair_82=0, fresh_rows=pairs))


def first(batches):
    return next(((cycle, i, row.label) for cycle, rows in enumerate(batches, 1)
                 for i, row in enumerate(rows) if row.preliminary), None)


def proof():
    a = Example("fiction-A", True, False)
    b = Example("fiction-B", False, True)
    c = Example("fiction-C", False, False)
    left, right = [a, b, c], [b, c, a._replace(label="fiction-D")]
    middle = [b, a, c]
    if not (project(left) == project(middle) == project(right)
            and [first([r])[1] for r in (left, middle, right)] == [0, 1, 2]):
        raise AssertionError("One preliminary out of three must not imply an ordinal")
    # The same preliminary and coverage totals can describe a pair elsewhere
    # or a pair on that very row. Neither projection shows an approved entry.
    aligned = [a._replace(pair_50=True), b._replace(pair_50=False), c]
    if project(left) != project(aligned) or project(left)["row_counts"]["approved"] != 0:
        raise AssertionError("Aggregate approval or receipt counts differ")
    if [sum(r.preliminary and r.pair_50 for r in rows) for rows in (left, aligned)] != [0, 1]:
        raise AssertionError("Expected separate and coincident evidence")
    lone, renamed = [a], [a._replace(label="fiction-E")]
    p, q = first([lone]), first([renamed])
    if project(lone) != project(renamed) or p[1] != 0 or q[1] != 0 or p[2] == q[2]:
        raise AssertionError("Single-row ordinal is observable, identity is not")
    # The second scheduled publication was not retained. Both possible
    # histories leave exactly the same visible first and third slots.
    histories = ([[c], [a], renamed], [[c], [b], renamed])
    visible = [[project(h[0]), None, project(h[2])] for h in histories]
    if visible[0] != visible[1] or [first(h)[0] for h in histories] != [2, 3]:
        raise AssertionError("Missing earlier publication cannot establish chronological first")
    return dict(checks=4, synthetic=True, possible_row_indices=[0, 1, 2], single_row_index=0,
                possible_first_slots=[2, 3], coincident_preliminary_and_pair=[0, 1],
                decision="Report the earliest observed preliminary count only. A one-row batch identifies its position, never its identity.",
                disproof="The same counts can place the price on another row or the same one with zero approved entries. A missing earlier slot prevents proving first occurrence.",
                official_credit=0, verified_trades=0, live_authority=False)
