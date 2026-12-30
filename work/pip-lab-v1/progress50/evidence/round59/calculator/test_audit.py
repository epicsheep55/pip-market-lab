"""PIP-425. Use the supplied invented example only."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


HERE = Path(__file__).resolve().parent
example = run_path(str(HERE.parent / "fiction.py"))["example"]
valid = run_path(str(HERE / "audit.py"))["valid"]


class Market(unittest.TestCase):
    def test_original_veto_retained_and_unmodified(self):
        case = example()
        self.assertTrue(case["market"]["rows"][0]["veto"])
        self.assertIs(valid(case), True)
        self.assertEqual(case, example())
        self.assertTrue(valid({"market": case["market"], "review": case["review"]}))

    def test_no_veto_prerequisite_or_fixed_ordinals(self):
        case = example()
        market = case["market"]
        market["rows"][0].update(macro_yes=True, veto=False, asset=7, pool=8)
        self.assertFalse(valid(case))  # second is no longer the first match
        market["selected"] = 0
        self.assertTrue(valid(case))
        market["rows"].pop()
        self.assertTrue(valid(case))

    def test_new_match_cannot_rescue_expired_first(self):
        for field in ("market", "migration"):
            case = example()
            first = case["market"]["rows"][0]
            first.update(veto=False, macro_yes=True)
            first[field] = 909  # age 11 at the first scan, 91 at review
            for selected in (0, 1):
                with self.subTest(field=field, selected=selected):
                    case["market"]["selected"] = selected
                    self.assertFalse(valid(case))
            first[field] = 829  # never eligible at scan
            self.assertTrue(valid(case))

    def test_two_clocks_at_both_instants(self):
        for field in ("migration", "market"):
            case = example()
            row = case["market"]["rows"][1]
            self.assertTrue(valid(case))  # both ages exactly 90
            row[field] = 909
            self.assertFalse(valid(case))
            row[field] = 1001
            case["review"] = 1001
            self.assertFalse(valid(case))  # future at scan
            row.update(market=911, migration=911)
            self.assertTrue(valid(case))
            row[field] = 910
            self.assertFalse(valid(case))

    def test_required_signals_and_exact_types(self):
        for field in ("verified", "same_asset", "same_pool", "covered", "migration_yes",
                      "rug_yes", "macro_yes", "veto"):
            case = example()
            row = case["market"]["rows"][1]
            for wrong in (not row[field], int(row[field]), None, "true"):
                with self.subTest(field=field, wrong=wrong):
                    row[field] = wrong
                    self.assertIs(valid(case), False)
        for field, wrong in (("asset", 2), ("pool", 1), ("venue", "PumpSwap"),
                             ("venue", None), ("venue", "other"), ("i", 0)):
            case = example()
            case["market"]["rows"][1][field] = wrong
            self.assertFalse(valid(case))

    def test_order_and_duplicate_indices_or_rows(self):
        case = example()
        market = case["market"]
        rows = market["rows"]
        rows[1]["scan"] = rows[0]["scan"]
        self.assertTrue(valid(case))  # distinct records, same second
        rows.append(dict(rows[1], i=2))
        self.assertFalse(valid(case))  # duplicate record relabeled
        rows.pop()
        rows.reverse()
        self.assertFalse(valid(case))
        rows.reverse()
        rows[0]["scan"] += 1
        self.assertFalse(valid(case))
        rows[0]["scan"] -= 1
        rows.append(dict(rows[1], i=1, scan=950))
        self.assertFalse(valid(case))
        rows[-1].update(i=2, scan=1001)
        self.assertFalse(valid(case))
        rows.pop()
        market["original_order"] = 1
        self.assertFalse(valid(case))

    def test_missing_surplus_and_malformed_records(self):
        for bad in (None, {}, False, [], 1, "x"):
            self.assertFalse(valid(bad))
            self.assertFalse(valid(dict(example(), market=bad)))
        source = example()
        for i in (0, 1):
            for field in source["market"]["rows"][i]:
                case = deepcopy(source)
                del case["market"]["rows"][i][field]
                self.assertFalse(valid(case))
        for part in ("rows", "selected", "original_order"):
            case = example()
            del case["market"][part]
            self.assertFalse(valid(case))
        for target in (lambda c: c["market"], lambda c: c["market"]["rows"][0]):
            case = example()
            target(case)["extra"] = True
            self.assertFalse(valid(case))

    def test_no_implicit_numeric_conversions(self):
        for n in (True, False, None, 0.0, 1.0, 910.0, 1000.0, -1, "1", 2**53):
            for field in ("i", "asset", "pool", "scan", "market", "migration", "review", "selected"):
                with self.subTest(n=n, field=field):
                    case = example()
                    target = (case if field == "review" else case["market"] if field == "selected"
                              else case["market"]["rows"][1])
                    target[field] = n
                    self.assertFalse(valid(case))


if __name__ == "__main__":
    unittest.main()
