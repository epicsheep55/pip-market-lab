"""Verify local synthetic records. No caller files or service inputs."""
from copy import deepcopy
from datetime import datetime, UTC
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "round25"
COSTS = HERE.parents[1] / "costs"
sys.path[:0] = [str(HERE), str(OLD)]
sys.dont_write_bytecode = True
import supplement

PINS = {
    "round26/adapter.py": "144639f9e92e2b57f77ef57dd8ca6f62ae9dfd684f1e0094f60593e9971b89dd",
    "round26/critic/review.py": "4af2413da7ef9050d7cd86d9692f8f4888cad73fd44faf894a6ca9b789deb402",
    "round27/adapter.py": "f225fc157bdf53381a5a906a5e1b2d59e26f30fb76184eb52c16909ac3ddadc0",
    "round27/breadth/conserve.py": "eb6b606c9b0d139f12d02890a5528816d98707e453c848940c24dd4cd6a62d71",
    "round27/efficiency/split.py": "b852d606e95a69d83d8a00b6f221e4a7d546ed59d1353097d46d8e12a5304f79",
    "round27/separation/link.py": "ff27853a886390c46c99fd23a2ca8951d39638abbd0128e7f3360663b4d0c1b7",
}
OWNERS = [
    ("evidence50", "supplement.py", "test_join.py", "Integrate the supplement, constrain accepted inputs and compare with Costs."),
    ("calculator", "calculator/timeline.py", "calculator/test_timeline.py", "Check UTC boundaries and consecutive event order."),
    ("controls", "controls/bindings.py", "controls/test_bindings.py", "Check IDs and link each credit to its sale and evidence."),
    ("fees", "fees/claim.py", "fees/test_claim.py", "Bind the expected deposit to the original expense receipt."),
    ("status", "status/movement.py", "status/test_movement.py", "Reconcile spendable cash and unpaid setup by event."),
    ("months", "months/allocation.py", "months/test_allocation.py", "Allocate repayments to the month credited."),
    ("progress_bars", "progress_bars/holds.py", "progress_bars/test_holds.py", "Distinguish incomplete, overdue and paid deposits."),
    ("regimes", "regimes/revocation.py", "regimes/test_revocation.py", "Detect revised evidence and changes inside an earlier cutoff."),
    ("outliers", "outliers/independent.py", "outliers/test_independent.py", "Independently reproduce each event and month-end balance."),
    ("critic", "critic/test_critic.py", "critic/test_critic.py", "Challenge malformed, duplicate and unsupported credits."),
]


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_inputs():
    supplement.verify_sources()
    for name, expected in PINS.items():
        assert sha(COSTS / name) == expected, "Changed Costs input " + name
    assert sha(OLD / "Status.json") == "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178"
    assert supplement.engine.status() == json.loads((OLD / "Status.json").read_bytes())


def test(owner, file):
    before, stream = sys.path[:], io.StringIO()
    try:
        spec = importlib.util.spec_from_file_location("_audit27_" + owner, file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        suite = unittest.defaultTestLoader.loadTestsFromModule(module)
        run = unittest.TextTestRunner(stream=stream).run(suite)
        assert run.wasSuccessful() and run.testsRun and not run.skipped, stream.getvalue()
        return run.testsRun
    finally:
        sys.path[:] = before


def examples():
    costs = run_path(str(COSTS / "round27/adapter.py"))
    checks = {}
    for label in ("later", "same_second", "month_boundary", "partial", "missing",
                  "open", "paid_late", "no_deposit", "split"):
        packet = costs["sample"]()
        purchase, sale, payment = packet["events"]
        if label == "same_second":
            payment["at"] = sale["at"]
        elif label == "month_boundary":
            payment["at"] = int(datetime(2026,2,1,tzinfo=UTC).timestamp())
            packet["as_of"] = packet["due_at"] = payment["at"]
        elif label == "partial":
            payment["amount"] = 17999
        elif label == "missing":
            packet["events"].pop()
        elif label == "open":
            packet.update(role="missing", due_at=None, events=[purchase,
                          dict(id="absent", kind="missing", at=sale["at"], asset=purchase["asset"])])
        elif label == "paid_late":
            payment["at"] = packet["due_at"]+1
        elif label == "no_deposit":
            purchase["rent"] = 0
            packet["events"].pop()
            packet["due_at"] = None
        elif label == "split":
            payment.update(at=sale["at"], amount=17999)
            packet["events"].append(dict(payment,id="r2",amount=30000))
            packet["events"].append(dict(payment,id="r3",amount=70000,at=sale["at"]+1))
        original = deepcopy(packet)
        producer = costs["adapt"](packet)
        frozen = deepcopy(producer)
        verified = supplement.exercise(producer["envelope"])
        assert original == packet and frozen == producer
        for name in ("cash","reserved","returned","held","verified_trades","live_authority","synthetic"):
            assert type(producer[name]) is type(verified[name]) and producer[name] == verified[name], (label,name)
        assert verified["held"] == (label in {"partial","missing","open"})
        assert verified["cash"] == {"partial":7892498,"missing":7874499,"open":7380000}.get(label,7992498)
        if label == "month_boundary":
            assert [m["closing_cash"] for m in verified["months"]] == [7874499,7992498]
        if label == "split":
            assert [e["cash"] for e in verified["events"]] == [7380000,7874499,7892498,7922498,7992498]
        checks[label] = verified
    return checks


def save(name, obj):
    contents = (json.dumps(obj,allow_nan=False,ensure_ascii=False,indent=2)+"\n").encode()
    dest = HERE / name
    if not dest.exists() or dest.read_bytes() != contents:
        tmp = dest.with_suffix(".pending")
        tmp.write_bytes(contents)
        tmp.replace(dest)
    assert json.loads(dest.read_bytes()) == obj
    print(name, sha(dest))


def main():
    if not __debug__ or sys.version_info[:2] != (3,12) or len(sys.argv) != 1:
        raise SystemExit("Run this check with Python 3.12 -B -I -S and no arguments")
    verify_inputs()
    team = json.loads((HERE.parent / "Team.json").read_text(encoding="utf-8-sig"))
    assert {r["id"] for r in team} == {r[0] for r in OWNERS} and len(team)==len(OWNERS)
    people = []
    for owner, code, checks, work in OWNERS:
        assert (HERE / code).is_file()
        count = test(owner, HERE / checks)
        people.append(dict(id=owner,team="evidence",file=code,check=checks,contribution=work,methods=count))
    cases = examples()
    verify_inputs()
    total = sum(r["methods"] for r in people)
    sources = {p.relative_to(HERE).as_posix():sha(p) for p in sorted(HERE.rglob("*.py"))}
    save("Contributions.json", people)
    save("Examples.json", cases)
    save("Tests.json", dict(synthetic=True,verified_trades=0,live_authority=False,methods=total,
          passed=total, failed=0, matched_costs_cases=len(cases), costs_inputs=PINS, sources=sources,
          prior_tests=supplement.OLD, prior_status=sha(OLD/"Status.json"),
          contributions=sha(HERE/"Contributions.json"),examples=sha(HERE/"Examples.json")))
    print(total, "methods passed.",len(cases),"matched Costs cases. Zero verified trades.")


if __name__ == "__main__":
    main()
