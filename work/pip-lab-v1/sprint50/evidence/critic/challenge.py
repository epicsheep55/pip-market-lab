"""Synthetic mutation tests for a frozen release. No observation files or live inputs."""
import ast
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[2] / "pulse33/operator/roadmap/build.py"
PIN = "1b03d326ac1a5e712ceeae4c371f8e5bb6c8a01ff18aa7d6a3498c488952d343"
GATES = [(1, 4), (0, 1), (0, 1), (0, 100), (0, 4), None]


def isolated_functions():
    raw = BUILD.read_bytes()
    assert sha256(raw).hexdigest() == PIN, "Review the new builder under another test"
    tree = ast.parse(raw)
    names = {"need", "model", "assert_gates", "Check", "validate", "bar", "card", "row"}
    tree.body = [s for s in tree.body if isinstance(s, (ast.FunctionDef, ast.ClassDef))
                 and s.name in names]
    assert {s.name for s in tree.body} == names
    scope = dict(json=json, OLD="const model=", ROOT=HERE, OUT=HERE / "mock.html",
                 HTMLParser=HTMLParser, esc=escape)
    exec(compile(tree, "<isolated-functions>", "exec"), scope)
    return scope


def model():
    steps = [dict(gone=a, n=b, todo=[["done" if i == 0 else "wait"]])
             for i, (a, b) in enumerate(GATES[:-1])]
    steps.append(dict(near="Your decision"))
    # Every invented link resolves only to this test.
    return dict(steps=steps, links={str(k): "challenge.py" for k in range(45)},
                lead="Research only. The first checklist is 25% complete.",
                asof="2026-12-30T22:10:17Z")


def document(data, pieces):
    return ("<div>" + "".join(pieces) + "</div><script>const model="
            + json.dumps(data) + ";\nconst get=0;</script>")


def rejects(fn, value):
    try:
        fn(value)
    except ValueError as err:
        return str(err)
    return None


def main():
    assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
    assert sys.dont_write_bytecode and __debug__
    b = isolated_functions()
    card, row = b["card"], b["row"]
    market = lambda n: card("$8 goal · Step 1", "Market checks", n, 4, "", False)
    sales = lambda n: card("$8 goal · Step 4", "Verified paper sales", n, 100, "", False)
    income = lambda a, n: card("$40k simulation", "$4,000 months", a, n, "", True)
    pieces = [market(1), sales(0), income(0, 4),
              card("US data · Software", "Offline reader tests", 75, 75, "", True),
              row("Taiwan closes", 0, 10, ""), row("US readings", 0, 2, ""),
              row("News pair", 0, 1, ""), row("Fixed stocks", 0, 4, ""),
              row("Full tests at target", 0, 34, ""), row("Months at target", 13, 126, ""),
              row("With higher costs", 12, 126, "")]
    original = document(model(), pieces)
    b["base"] = lambda: original
    validator = b["validate"]
    assert validator(original.encode())["gates_unchanged"] is True
    frozen = sha256(original.encode()).digest()
    results = {}

    def probe(name, trial, should_reject):
        assert trial != original
        error = rejects(validator, trial.encode())
        assert bool(error) == should_reject, (name, error)
        # Equivalent to the byte check only. No release verifier or market-reader call.
        assert sha256(trial.encode()).digest() != frozen
        results[name] = dict(structure=error or "accepted", frozen_bytes="rejected")

    def swap(name, i, value):
        changed = pieces.copy()
        changed[i] = value
        probe(name, document(model(), changed), False)

    # Actual step counter changes must fail, even if they remain within bounds.
    for i, name in enumerate(("stale_review", "rule_renamed", "open_debit", "test_sales", "overlap_checks")):
        m = model()
        m["steps"][i]["gone"] += 1
        probe(name, document(m, pieces), True)
    m = model()
    m["steps"][5].update(gone=1, n=1)
    probe("score_owner_choice", document(m, pieces), True)
    m = model()
    m["steps"][1]["todo"][0][0] = "done"
    probe("change_checklist_without_count", document(m, pieces), True)

    # Static snippets are exact outputs of the isolated production card/row methods.
    swap("stale_approval_badge", 0, market(2))
    swap("wrong_budget_pair_badge", 0, market(3))
    swap("admin_receipts_as_sales", 1, sales(10))
    swap("fictional_tests_as_sales", 1, sales(75))
    swap("duplicate_restarts_as_sales", 1, sales(60))
    swap("selection_as_close", 4, row("Taiwan closes", 10, 10, ""))
    swap("future_slot_as_reading", 5, row("US readings", 1, 2, ""))
    swap("missing_counterpart", 6, row("News pair", 1, 1, ""))
    swap("four_assignments_as_fills", 7, row("Fixed stocks", 4, 4, ""))
    swap("count_variants_as_months", 2, income(0, 64))
    swap("pool_overlap_in_one_series", 9, row("Months at target", 25, 126, ""))
    swap("best_month_as_average", 8, row("Full tests at target", 1, 34, ""))
    swap("inconsistent_width", 0, pieces[0].replace("width:25.000000%", "width:100.000000%"))
    swap("spoken_count_only", 1, pieces[1].replace('aria-valuenow="0"', 'aria-valuenow="75"'))
    swap("headline_count_only", 1, pieces[1].replace("0 / 100", "75 / 100"))
    for key, value in (("lead", "25% of the whole project is complete."),
                       ("asof", "2026-12-31T08:00:00Z")):
        m = model()
        m[key] = value
        probe("misleading_" + key, document(m, pieces), False)
    # JSON booleans and integer values compare equal in Python. Require exact types.
    m = deepcopy(model())
    m["steps"][0]["gone"] = True
    probe("boolean_instead_of_count", document(m, pieces), False)
    assert rejects(lambda t: market(t), True) == "Bad measure"

    # Synthetic counterexamples, including positive controls to avoid a reject-all test.
    early, late = "2026-12-30T22:10:17Z", "2026-12-30T22:10:17.900Z"
    assert early > late and datetime.fromisoformat(early) < datetime.fromisoformat(late)
    event = ("rule-a", "coin-a", "entry-1", "exit-1")
    repeats = [event] * 60
    assert len(set(repeats) - {event}) == 0
    assert len(set(repeats + [("rule-a", "coin-a", "entry-2", "exit-2")]) - {event}) == 1
    gains = [6000, -1600, -1600, -1600]
    assert sum(g >= 4000 for g in gains) == 1 and sum(gains) / len(gains) == 300
    normal, stress = set(range(1, 14)), set(range(1, 13))
    assert len(normal | stress) == 13 and len(normal) + len(stress) == 25
    accepted = sum(v["structure"] == "accepted" for v in results.values())
    output = dict(synthetic_only=True, builder=PIN, results=results, mutations=len(results),
                  accepted_by_structure=accepted, rejected_by_structure=len(results)-accepted,
                  rejected_by_frozen_bytes=len(results), observations=0, orders=0)
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
