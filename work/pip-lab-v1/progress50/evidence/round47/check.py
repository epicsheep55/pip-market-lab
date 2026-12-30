"""PIP-392. Read-only independent checks of the populated template and refusal stages."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
OWNERS = {
    "evidence50": "Link one synthetic selection, ballot, pair and cost decision. Test 180 scalar changes.",
    "controls": "Select in original order, retaining vetoes and checking duplicates.",
    "months": "Reconcile millisecond and second clocks, receipts and expiries.",
    "outliers": "Check identity, exact minimum, raw units, impact and step amounts.",
    "calculator": "Invoke the unchanged prior receipt and cost reader with pinned lab code.",
    "fees": "Independently reconcile charges, rent, recovery, debit and spendable cash.",
    "status": "Bind separate fictional review roles to the original ordered packet.",
    "regimes": "Reject ambiguous, oversized and malformed JSON.",
    "progress_bars": "Map required evidence and forbid credit, trust and authority in every output.",
    "critic": "Challenge order, identity, clock, ballot, cost and review substitutions independently.",
}
PRECEDENTS = ("evidence/round29/discovery.py", "evidence/round29/status/identity.py",
               "evidence/round29/fees/votes.py", "evidence/round29/calculator/freshness.py",
               "evidence/round29/outliers/selection.py", "evidence/round35/gate.py",
               "execution/round25/Contract.md", "execution/round27/Contract.md")


def digest(raw):
    return sha256(raw).hexdigest()


def fixed(path):
    assert path.resolve() == path and path.is_relative_to(LAB)
    return path.read_bytes()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       allow_nan=False, indent=2) + "\n").encode("utf8")


def tested(owner):
    file = HERE/"test_witness.py" if owner == "evidence50" else HERE/owner/"test_audit.py"
    spec = spec_from_file_location("test47_" + owner, file)
    m = module_from_spec(spec)
    spec.loader.exec_module(m)
    suite = unittest.defaultTestLoader.loadTestsFromModule(m)
    log = StringIO()
    outcome = unittest.TextTestRunner(stream=log,failfast=True).run(suite)
    if not outcome.wasSuccessful() or not outcome.testsRun or outcome.skipped or outcome.expectedFailures:
        raise AssertionError(log.getvalue())
    return dict(id=owner, team="evidence", contribution=OWNERS[owner],
                tests=file.relative_to(HERE).as_posix(), methods=outcome.testsRun)


def inspect(x):
    # Direct reconciliation from the concrete example, separate from the validator.
    assert x["mode"] == "synthetic-only" and x["independent"]["synthetic"] is True
    b = x["body"]
    original = b["rows"]
    assert len(original) == 2 and original[0]["veto"] and not original[1]["veto"]
    assert b["selected"] == original[1]["i"] == 1
    assert original[0]["cycle"] < original[1]["cycle"]
    choice = original[1]
    assert {v["agent"] for v in choice["votes"] if v["vote"] == "YES"} == {
        "RUG_GUARD", "MIGRATION", "MACRO_CHIEF"}
    x = b["handoff"]
    s = x["screen"]
    assert (s["mint"], s["pool"]) == ("1"*31+"2", "1"*31+"3")
    assert sum(v["vote"] == "YES" for v in s["votes"]) == 3 and not s["vetoes"]
    assert not s["entered"] and not s["approved"] and s["event"] == "skip"
    assert b["review_at"] == s["at"] == 1000
    assert choice["at_ms"] - choice["migration_ms"] == choice["at_ms"] - choice["market_ms"] == 90000
    buy, sale = s["buy"], s["sale"]
    assert b["review_at"] - buy["at"] == 60 and sale["at"] - buy["at"] == 12
    assert all(leg["requested_bps"] == 74 for leg in x["receipts"].values())
    assert buy["input_raw"] == 500000 and sale["input_raw"] == buy["minimum_raw"] == 993
    assert sale["minimum_raw"] == 486374
    terms = b["fee_packet"]["terms"]
    debit = buy["input_raw"] + sum(terms["entry_fees"].values()) + terms["rent"]
    net = sale["minimum_raw"] - sum(terms["exit_fees"].values())
    recovery = net - sum(terms["entry_fees"].values())
    assert debit == 501600 <= 620000 and recovery == 485174 >= 475000
    assert debit - net == 15826 and 8_000_000 - debit + net == 7984174
    assert b["summary"]["cash_change"] == net - debit
    return dict(principal=500000, minimum_token_raw=993, sale_minimum=486374,
                debit=debit, net_sale=net, recovery_excluding_rent=recovery, rent_locked=terms["rent"],
                spendable_after_pair=8_000_000 - debit + net, change=net - debit,
                cash_unit="micro-USDC", votes_yes=3, required_for_entry=10)


def checked():
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode and len(sys.argv) == 1):
        raise SystemExit("Use Python 3.12 -B -I -S without arguments.")
    people = [tested(owner) for owner in OWNERS]
    assert len(people) == len({role["id"] for role in people}) == 10
    witness = run_path(str(HERE/"witness.py"))
    template = witness["encode"](witness["example"]())
    x = json.loads(template)
    assert template == witness["encode"](witness["example"]())
    arithmetic = inspect(x)
    results = {}
    casebook = run_path(str(HERE/"test_witness.py"))
    for label, (stage, packet) in casebook["reference"]().items():
        observed = witness["check"](witness["encode"](packet))
        assert encoded(observed) == encoded(casebook["expected"](stage))
        results[label] = observed["reason"]
    assert set(results.values()) == {"envelope", "selection", "identity", "clocks", "pricing",
                                     "costs", "independent", "synthetic_complete"}
    needs = json.loads(fixed(HERE/"progress_bars/Needs.json"))
    assert [row["check"] for row in needs["requirements"]] == [1,2,3,4]
    for item in needs["requirements"]:
        for link in item["fields"]:
            value = x
            for name in link.split("."):
                value = value[name]
    count = sum(row["methods"] for row in people)
    prior = {name:digest(fixed(LAB/name)) for name in PRECEDENTS}
    for path, pin in witness["_source"]("calculator")["PINS"].items():
        name = "execution/" + path
        assert name.endswith(".py") and digest(fixed(LAB/name)) == pin
        prior[name] = pin
    code = {path.relative_to(HERE).as_posix(): digest(fixed(path))
            for path in sorted(HERE.rglob("*.py"))}
    report = dict(task="PIP-392", methods=count, passed=count, failed=0, example=arithmetic,
                  result=witness["check"](template), cases=results, scalar_refusals=180,
                  template=digest(template), contributions=digest(encoded(people)),
                  requirements=digest(fixed(HERE/"progress_bars/Needs.json")),
                  sources=prior, code=code)
    return {"Template.json":template, "Contributions.json":encoded(people), "Results.json":encoded(report)}


if __name__ == "__main__":
    for name, raw in checked().items():
        assert fixed(HERE/name) == raw, "Mismatch in " + name
        print(name, digest(raw))
    print("Synthetic checks passed. No verified trades, trust, official credit or trading authority.")
