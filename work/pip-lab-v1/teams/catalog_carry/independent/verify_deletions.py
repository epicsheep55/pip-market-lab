"""PIP-286 synthetic tests of strongest-name deletion. Local source files only."""
import hashlib
import json
import random
import sys
import unittest
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from independent.deletions import calculate_deletions, check_deletions
from independent.fixtures import compact, row, sample
from independent.rebuild import calculate, dollars, Mismatch


def one(h):
    return calculate_deletions(h)["liquid"]["50"]


def structured(h):
    return {a:{bp:{"deletion":d} for bp,d in values.items()}
            for a,values in calculate_deletions(h).items()}


def size_change():
    return compact(
        [row(i) for i in range(1, 7)],
        [row(1, 200, False)]+[row(i) for i in range(2, 7)],
        [row(1, 200, False)]+[row(i,100,False) for i in range(2, 6)]+[row(6,110,False)],
    )


class OmissionTests(unittest.TestCase):
    def test_full_history(self):
        h = sample()
        e = structured(h)
        check = check_deletions(h, e)
        self.assertEqual(check["fields_checked"], 272)
        self.assertEqual(check["replays"], 18)
        self.assertEqual(check["positive_ids_removed"], 6)
        self.assertEqual(e["broad"]["20"]["deletion"]["omitted"], "3")
        self.assertEqual(e["broad"]["50"]["deletion"]["omitted"], "2")
        self.assertFalse(e["broad"]["50"]["deletion"]["beats_cash"])

    def test_exact_contribution_breaks_displayed_tie(self):
        initial = [row(2,199), row(10,199)]
        tied = one(compact(initial, [row(2,202,False),row(10,202,False)]))
        self.assertEqual(tied["omitted"], "2")
        h = compact(initial, [row(2,202,False),row(10,"202.000000000001",False)])
        base = calculate(h)["liquid"]["50"]["carry"]
        self.assertEqual(base["by_id"]["2"], base["by_id"]["10"])
        self.assertEqual(one(h)["omitted"], "10")

    def test_cash_test_precedes_rounding(self):
        h = compact([row(1,199), row(2,199)],
                    [row(1,202,False), row(2,"201.00000000001",False)])
        result = one(h)
        self.assertEqual(result["omitted"], "1")
        self.assertEqual(result["cases"]["carry"]["net"], "0.000000")
        self.assertIs(result["beats_cash"], True)

    def test_no_replacement(self):
        h = compact([row(i) for i in range(1, 7)],
                    [row(1,200,False)]+[row(i,100,False) for i in range(2,7)])
        d = one(h)
        self.assertEqual(d["omitted"], "1")
        for c in d["cases"].values():
            self.assertEqual(set(c["by_id"]), {"2","3","4","5"})
            self.assertEqual(c["end"], dollars(620+2480*Q(199,201)))

    def test_recalculate_later_size(self):
        h = size_change()
        initial = calculate(h)["liquid"]["50"]["carry"]
        d = one(h)
        self.assertEqual(d["omitted"], "1")
        replacement = d["cases"]["carry"]["by_id"]["6"]
        self.assertEqual(replacement, dollars(620*(Q(11,10)*Q(199,201)-1)))
        self.assertNotEqual(initial["by_id"]["6"], replacement)

    def test_no_positive_name(self):
        for h in (compact([]), compact([row(1,199)], [row(1,201,False)]), compact([row(1)])):
            d = one(h)
            self.assertIsNone(d["omitted"])
            self.assertIs(d["beats_cash"], False)
            self.assertEqual(d["cases"]["carry"], calculate(h)["liquid"]["50"]["carry"])

    def test_gap_and_unpriced_passive(self):
        self.assertIsNone(one(compact([row(1)], None)))
        self.assertIsNone(one(compact([row(1)], [])))
        missing = one(compact([row(1),row(2)], [row(1,200,False),row(2,100,False)], []))
        self.assertEqual(missing["cases"]["hold"]["state"], "missing")
        self.assertEqual(missing["cases"]["carry"]["state"], "complete")
        recovered = one(compact([row(1)], [row(1,200,False)], []))
        self.assertEqual(recovered["cases"]["hold"]["state"], "complete")
        self.assertEqual(recovered["cases"]["hold"]["end"], "3100.000000")

    def test_invalid_claims(self):
        h = size_change()
        for key, value in (("omitted","2"),("beats_cash",1),("cases",{})):
            e = structured(h)
            e["liquid"]["50"]["deletion"][key] = value
            with self.assertRaises(Mismatch):
                check_deletions(h, e)

    def test_seeded_episodes(self):
        # Each account is independently priced two ways in _contributions().
        rng = random.Random(28602)
        for _ in range(20):
            h = compact(*[[row(i, rng.randint(1,500), rng.choice((False, True, True)))
                           for i in (1,2,3,4,5,6,101,102)] for _ in range(12)])
            values = calculate_deletions(h)
            for costs in values.values():
                for d in costs.values():
                    self.assertIsNotNone(d)
                    self.assertNotIn(d["omitted"], d["cases"]["carry"]["by_id"])


def details(count):
    h = size_change()
    d = one(h)
    base = calculate(h)["liquid"]["50"]["carry"]
    return {
        "study": "PIP-286 independent deletion tests",
        "attribution": "Data provided by [CoinLore](https://www.coinlore.com/)",
        "data": "Invented prices and membership only. No catalog observations read.",
        "test_methods_passed": count,
        "seeded_carry_books_checked_by_contiguous_episode": 20*3*2*2,
        "sources_sha256": {n:hashlib.sha256((HERE/n).read_bytes()).hexdigest()
                           for n in ("fixtures.py","rebuild.py","deletions.py","verify_deletions.py")},
        "resizing_at_50bp": {"removed":d["omitted"], "id6_before":base["by_id"]["6"],
                             "id6_after":d["cases"]["carry"]["by_id"]["6"]},
    }


def main():
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not __debug__ or sys.argv[1:] not in (["record"], ["check"])):
        raise SystemExit("Use Python 3.12 -B -I -S verify_deletions.py record or check")
    results = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(OmissionTests))
    if not results.wasSuccessful():
        raise SystemExit("Omission checks failed")
    receipt = HERE/"DeletionSynthetic.json"
    blob = (json.dumps(details(results.testsRun), indent=2, sort_keys=True)+"\n").encode()
    if sys.argv[1] == "record":
        with receipt.open("xb") as f:
            f.write(blob)
    if receipt.read_bytes() != blob:
        raise SystemExit("Omission evidence changed")
    print("Synthetic only", hashlib.sha256(blob).hexdigest())


if __name__ == "__main__":
    main()
