"""Verified rerun of the primary and continuation. Uses fixed receipts without replacing them."""
import json
import sys
import unittest
from decimal import Decimal as D
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import ROOT, sha, write
import rebuild2 as rr
import synthetic2 as examples
import continue_cases
import verifier
import cents


def main(short):
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3, 12)
    assert sha(ROOT/"ContinuationSeal.json") == "be314a66a7aeac137f8f34a66897c89a438f70b808a0dde44051942a585a85f3"
    assert continue_cases.pins() == json.loads((ROOT/"ContinuationSeal.json").read_bytes())["files"]
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(examples.Test)
    assert unittest.TextTestRunner(verbosity=1).run(tests).wasSuccessful()
    px = rr.Prices()
    jobs = list(product(rr.ALL,rr.FEES,rr.PRIMARY,[rr.NORMAL],["2016-01","2021-01"]))
    jobs.extend(product(rr.LEGACY,rr.FEES,rr.PAYOUT,["late","gap"],["2016-01"]))
    for s, c in product(rr.ALL, rr.FEES):
        h, orders = rr.replay(px, s, c, "retain", rr.NORMAL, "2016-01", capital=D(8))
        assert not orders and h[-1]["closing"] == 8
    cases, detail, trades, old = rr.score(px, jobs, {}, True)
    expected = json.loads((ROOT/"Primary.json").read_bytes())
    assert old == expected["primary_checked"]
    for name, data in [("Accounts", cases), ("Months", detail), ("Events", trades)]:
        assert write(name+".csv", data) == expected["outputs"][name]
    if not short:
        result = continue_cases.continuation()
        assert result == json.loads((ROOT/"Cohorts.json").read_bytes())
    verifier.verify()
    cents.verify()
    print("Rechecked primary, synthetic and receipt comparisons",
          "using saved cohort rows" if short else "including a complete fresh replay")


if __name__=="__main__":
    main(sys.argv[1:]==["quick"])
