"""Python 3.12 -B -I -S test_audit.py. Only the supplied fictional example is used."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
example = runpy.run_path(str(HERE.parent / "fiction.py"))["example"]
valid = runpy.run_path(str(HERE / "audit.py"))["valid"]


class FictionalCostCheck(unittest.TestCase):
    def test_original_is_read_only(self):
        case = example()
        before = deepcopy(case)
        self.assertIs(valid(case), True)
        self.assertEqual(case, before)

    def test_both_exact_limits_and_one_micro_unit_either_way(self):
        for debit_delta in (-1,0,1):
            for recovery_delta in (-1,0,1):
                case = example()
                for source in ("pair","costs"):
                    case[source]["sale"]["minimum"] = 476200+recovery_delta
                case["costs"].update(rent=119400+debit_delta, debit=620000+debit_delta,
                                     net_recovery=475000+recovery_delta)
                self.assertIs(valid(case),debit_delta <= 0 and recovery_delta >= 0)

    def test_no_missing_cost_fields(self):
        for k in example()["costs"]:
            case = example()
            del case["costs"][k]
            self.assertIs(valid(case),False,k)
        for side in ("entry","exit"):
            for k in example()["costs"][side]:
                case = example()
                del case["costs"][side][k]
                self.assertIs(valid(case),False,(side,k))

    def test_reject_partial_or_nonsynthetic_input(self):
        for malformed in (None, [], {}, dict(example(),mode="live"), dict(example(),pair=None),
                          dict(example(),costs=None), dict(example(),pair={})):
            self.assertIs(valid(malformed),False)

    def test_all_charge_categories_require_nonnegative_integers(self):
        for side in ("entry","exit"):
            for k in example()["costs"][side]:
                for bad in (None, False, True, "0", -1, 0.0):
                    case = example()
                    case["costs"][side][k] = bad
                    self.assertIs(valid(case),False,(side,k,bad))
        for k in ("principal","refund_assumed","rent","debit","net_recovery"):
            case = example()
            case["costs"][k] = float(case["costs"][k])
            self.assertIs(valid(case),False,k)

    def test_no_extra_or_expected_credit(self):
        for extra in (dict(refund_assumed=1),dict(refund_assumed=False),dict(credit=1000)):
            case = example()
            case["costs"].update(extra)
            self.assertIs(valid(case),False)
        case = example()
        case["costs"]["entry"]["replacement"] = 0
        self.assertIs(valid(case),False)

    def test_duplicate_and_foreign_legs(self):
        case = example()
        case["costs"]["sale"] = deepcopy(case["costs"]["buy"])
        self.assertIs(valid(case),False)
        for field,value in (("pool",3),("asset",4),("units_in",992),("side","buy")):
            case = example()
            for source in ("pair","costs"):
                case[source]["sale"][field] = value
            self.assertIs(valid(case),False,field)

    def test_all_copied_values_match_types_and_amounts(self):
        for side in ("buy","sale"):
            for k,original in example()["pair"][side].items():
                case = example()
                leg = case["costs"][side]
                leg[k] = float(original) if type(original) in (bool,int) else ("wrong" if original else 5)
                self.assertIs(valid(case),False,(side,k))
            case = example()
            case["costs"][side]["received"] += 1
            self.assertIs(valid(case),False)
            case = example()
            for source in ("pair","costs"):
                case[source][side]["asset"] = True
            self.assertIs(valid(case),False)

    def test_reported_totals_must_reconcile(self):
        for field,change in (("debit",-1000),("debit",1),("net_recovery",600),
                              ("net_recovery",-1000),("net_recovery",-1),("principal",1)):
            case = example()
            case["costs"][field] += change
            self.assertIs(valid(case),False,(field,change))

    def test_same_total_different_entry_charge(self):
        case = example()
        case["costs"]["entry"]["setup"] += 1
        case["costs"]["exit"]["priority"] -= 1
        self.assertIs(valid(case),False)
        case["costs"]["debit"] += 1
        self.assertIs(valid(case),True)


if __name__ == "__main__":
    unittest.main()
