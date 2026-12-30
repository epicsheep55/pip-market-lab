"""Create once, or reproduce, synthetic review evidence. No market observations."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_reader as t
import reader as r


def samples():
    return {
        "complete": {},
        "missed": {"missing": {4}},
        "refusal": {"refuse": (1, "PYTH.1.expected")},
        "peer": {"errors": {(5, "PYTH.1.minimum"): "clock"}},
        "selected": {"errors": {(5, "JUP.1.minimum"): "no_offer"}},
        "delayed_only": {"errors": {(4,"JUP.0.minimum"): "impact"}},
        "fragile": {"amounts": {(k,"JUP.1.minimum"): 700_000 if k == 2 else 625_200
                                for k in range(2,22)}},
        "mixed": {"amounts": {(k,"JUP.1.minimum"): 625_000 for k in range(2,22)}},
        "zero_cash": {"amounts": {(k,"JUP.1.minimum"): 626_200 for k in range(2,22)}},
    }


def documents():
    names = unittest.defaultTestLoader.getTestCaseNames(t.Proof)
    run = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(t.Proof))
    r.require(run.wasSuccessful() and run.testsRun == len(names) and not run.skipped, "failed preflight")
    files = ("reader.py", "arithmetic.py", "test_reader.py", "preflight.py")
    frozen = {f:r.sha((HERE/f).read_bytes()) for f in files}
    proof = {"evidence": "Synthetic receipts only. No provider data or trading.",
             "code": frozen, "python": sys.version.split()[0], "passed": names, "sample": {}}
    artifacts = {}
    for case, options in samples().items():
        report = t.Proof().data(**options)
        report["evidence"] = "Synthetic fixture for independent protocol checks. No provider observations."
        raw = r.encode(report)
        proof["sample"][case] = dict(report_sha256=r.sha(raw), sent=report["coverage"]["sent"],
                                      primary=report["results"]["primary"])
        if case == "complete":
            artifacts["Synthetic-day.json"] = raw
    artifacts["Preflight.json"] = r.encode(proof)
    return artifacts


if __name__ == "__main__":
    r.require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
              and __debug__ and sys.version_info[:2] == (3, 12), "use Python 3.12 -B -I -S")
    r.require(sys.argv[1:] in ([], ["write"]), "use no argument to verify")
    for name, expected in documents().items():
        path = HERE / name
        if sys.argv[1:] == ["write"]:
            with path.open("xb") as file:
                file.write(expected)
        r.require(path.read_bytes()==expected, "evidence mismatch")
        print(name, r.sha(expected))
