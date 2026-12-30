"""Repeat the synthetic suite and emit one reproducible receipt into this directory only."""
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixtures as fx
import test_review
import verify


def run():
    verify.need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
                and sys.version_info[:2] == (3, 12), "use Python 3.12 -I -B -S")
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(test_review)
    names = [t.id() for group in suite for t in group]
    buf = StringIO()
    check = unittest.TextTestRunner(stream=buf).run(suite)
    if not check.wasSuccessful() or check.skipped or check.testsRun != len(names):
        print(buf.getvalue(), file=sys.stderr)
        raise SystemExit(1)
    pairs, swapped = [], []
    for want, cases in ((pairs, [fx.counterexample(0, i) for i in range(4)]),
                        (swapped, [fx.exchanged(False), fx.exchanged(True)])):
        for data in cases:
            pair, gap = fx.packet(0, data)
            want.append({"parent_digest": sha256(fx.encode(pair)).hexdigest(),
                         "approved_quarter": gap["groups"]["approved"]["quarter"]})
    out = {
        "scope": "PIP-91 independent synthetic check only. No released reports or event data used.",
        "design": verify.PIN,
        "python": sys.version.split()[0],
        "passed": check.testsRun,
        "groups": names,
        "seeded_inputs": test_review.RANDOM_RUNS,
        "group_horizon_comparisons": test_review.RANDOM_RUNS * 6,
        "allocation_cross_checks": 2000,
        "operator_validate_accepted_infeasible_cases": 6,
        "equal_parent_changed_coverage": pairs,
        "equal_margins_changed_joint_count": swapped,
        "sources": fx.PINS,
        "checks": {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(HERE.glob("*.py"))},
    }
    packet = (json.dumps(out, sort_keys=True, indent=2) + "\n").encode("ascii")
    receipt = HERE / "Synthetic.json"
    if not receipt.exists():
        with receipt.open("xb") as dest:
            dest.write(packet)
    verify.need(receipt.read_bytes() == packet, "preserve original receipt, use a separate run")
    print(check.testsRun, "groups passed.", receipt.name, sha256(packet).hexdigest())


if __name__ == "__main__":
    run()
