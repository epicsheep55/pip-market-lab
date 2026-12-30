"""Sealed count and independent synthetic first-exclusion checks."""
from decimal import Decimal
import json
from pathlib import Path
from runpy import run_path
import unittest


module = run_path(str(Path(__file__).resolve().with_name("audit.py")))
population, stages, counts = (module[k] for k in ("_population", "_stages", "_counts"))
T = module["START"] + 95


def observation(i=0, **replace):
    row = dict(i=i, at=T, migration_at=T-10, asset=1, pool=2,
               principal=500_000, amount=500_000, back=123, dex=True, source=True,
               confirmed=True, covered=True, same_mint=True, same_pool=True,
               migration=True, rug=True, quote=True, macro=False, veto=True)
    return dict(row, **replace)


class PopulationTests(unittest.TestCase):
    def test_sealed_population(self):
        result = module["proof"]()
        self.assertEqual(result, dict(totals=[179, 144, 37, 1, 0], sizes={
            "500000": [105, 82, 18, 1, 0], "750000": [57, 46, 3, 0, 0], "820000": [17, 16, 16, 0, 0]}))
        self.assertEqual(json.loads(json.dumps(result)), result)
        for values, drops in ((result["totals"], [35, 107, 36, 1]),
                              (result["sizes"]["500000"], [23, 64, 17, 1]),
                              (result["sizes"]["750000"], [11, 43, 3, 0]),
                              (result["sizes"]["820000"], [1, 0, 16, 0])):
            self.assertEqual([a-b for a,b in zip(values, values[1:])], drops)
            self.assertEqual(sum(drops) + values[-1], values[0])

    def test_first_failure_only_and_repeat_retained(self):
        rows = [observation(0, source=False, rug=False), observation(1, rug=False),
                observation(2, quote=False, amount=None, back=None), observation(3), observation(4)]
        result, _ = population(rows)
        self.assertEqual(result["totals"], [5,4,3,2,0])

    def test_zero_preliminary_size_stays_visible(self):
        result, _ = population([observation(principal=900_000, amount=None, back=None,
                                           quote=False, source=False), observation(1)])
        self.assertEqual(result["sizes"]["900000"], [1,0,0,0,0])

    def test_distinct_source_and_coverage_flags(self):
        for name in ("dex", "source", "confirmed", "covered", "same_mint", "same_pool"):
            with self.subTest(name=name):
                self.assertEqual(sum(stages(observation(**{name:False}))), 1)
        self.assertEqual(sum(stages(observation(pool=1))), 1)

    def test_migration_boundary_to_one_millisecond(self):
        for age, passed in (("-0.001",False), ("0",True), ("90",True), ("90.001",False)):
            self.assertIs(stages(observation(migration_at=Decimal(T)-Decimal(age)))[1], passed)
        self.assertFalse(stages(observation(migration_at=None))[1])

    def test_both_preliminary_checks_required(self):
        for name in ("migration", "rug"):
            self.assertEqual(sum(stages(observation(**{name:False}))), 2)

    def test_quote_and_both_risk_conditions_required(self):
        self.assertFalse(stages(observation(macro=True))[-1])
        self.assertFalse(stages(observation(veto=False))[-1])
        self.assertFalse(stages(observation(quote=False, amount=None, back=None, macro=True, veto=False))[-1])

    def test_missing_or_substituted_amount(self):
        for change in (dict(amount=499_999), dict(amount=None), dict(back=None), dict(back=0),
                       dict(back=True), dict(amount=500_000.0), dict(quote=False), dict(principal=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                stages(observation(**change))

    def test_dates_and_exact_flags(self):
        for change in (dict(at=module["START"]-1), dict(at=module["END"]),
                       dict(quote=1), dict(macro=0), dict(covered=None), dict(veto="yes")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                stages(observation(**change))

    def test_source_order_is_not_repaired(self):
        for rows in ([], [observation(1)], [observation(0), observation(0)], [observation(False)]):
            with self.assertRaises(ValueError):
                population(rows)

    def test_late_stage_cannot_restore_dropped_row(self):
        with self.assertRaises(ValueError):
            counts([(True, False, True, False, False)])


if __name__ == "__main__":
    unittest.main()
