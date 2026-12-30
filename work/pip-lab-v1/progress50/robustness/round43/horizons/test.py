import json
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
mod = module_from_spec(spec)
spec.loader.exec_module(mod)
FULL = "daily", "full", "kucoin", "0"
RESTART = "daily", "restart", "kucoin", "0"


def fixture():
    return {key: [] for key in product(mod.RULES, mod.WINDOWS, mod.FEEDS, mod.FEES)}


def sale(**changes):
    row = dict(decision="2026-08-01T00:00Z", symbol="A", entry="2026-08-01T01:00Z",
               exit="2026-08-02T01:00Z", reason="time", units="0.1", buy="5", sell="4",
               debit="0.501", credit="0.399", net="-0.102", gross="-0.1",
               settled="7.898", cap="0.62")
    return dict(row, **changes)


class Reuse(unittest.TestCase):
    def test_every_case_same_event(self):
        cases = {k: [sale()] for k in fixture()}
        r = json.loads(json.dumps(mod.analyze(cases)))
        self.assertEqual((r["rows"], r["raw_unique"], r["exact_unique"], r["feed_raw_unique"]),
                         (64, 1, 4, 2))
        self.assertEqual((r["restart_rows"], r["repeated_restart"], r["fresh"]), (32, 32, 0))
        self.assertEqual(r["exact_multiplicity"], {"16": 4})
        self.assertEqual(r["exact_shared_rules"], 4)
        self.assertEqual(r["across_rules"]["full|kucoin|0"]["rows"], 8)
        self.assertEqual(r["across_fees"]["daily|full|kucoin"]["shared"], 1)

    def test_running_balance_and_format_not_sale_terms(self):
        cases = fixture()
        cases[FULL], cases[RESTART] = [sale()], [sale(settled="9", units="0.1000", cap="0.61")]
        r = mod.analyze(cases)
        self.assertEqual((r["repeated_restart"], r["cap_sensitive_unique"]), (1, 2))

    def test_changed_execution_terms(self):
        for key in (*mod.TERMS, "exit", "reason"):
            with self.subTest(key=key):
                value = {"exit": "2026-08-01T07:00Z", "reason": "stop"}.get(key, "0.123")
                cases = fixture()
                cases[FULL], cases[RESTART] = [sale()], [sale(**{key: value})]
                r = mod.analyze(cases)
                self.assertEqual((r["raw_unique"], r["exact_unique"], r["repeated_restart"]), (1, 2, 0))
                self.assertEqual(r["by_restart"]["|".join(RESTART)]["changed_terms"], 1)

    def test_cross_rule_is_not_same_case_restart(self):
        cases = fixture()
        cases[FULL] = [sale()]
        cases["r25", "restart", "kucoin", "0"] = [sale()]
        r = mod.analyze(cases)
        self.assertEqual((r["exact_unique"], r["repeated_restart"]), (1, 0))

    def test_same_time_different_coins(self):
        cases = fixture()
        cases[FULL], cases[RESTART] = [sale()], [sale(symbol="B")]
        r = mod.analyze(cases)
        self.assertEqual((r["raw_unique"], r["repeated_restart"]), (2, 0))

    def test_carry_does_not_count_as_august_decision(self):
        cases = fixture()
        cases[FULL] = [sale(decision="2026-07-31T00:00Z", entry="2026-07-31T01:00Z",
                            exit="2026-08-01T01:00Z")]
        cases[RESTART] = [sale()]
        r = mod.analyze(cases)["by_restart"]["|".join(RESTART)]
        self.assertEqual((r["carried"], r["full_tail"], r["restart_only"]), (1, 0, 1))

    def test_missing_and_empty_accounts_differ(self):
        self.assertEqual(mod.analyze(fixture())["rows"], 0)
        with self.assertRaises(ValueError):
            mod.analyze({})

    def test_duplicate_row(self):
        cases = fixture()
        cases[FULL] = [sale(), sale()]
        with self.assertRaises(ValueError):
            mod.analyze(cases)


if __name__ == "__main__":
    unittest.main()
