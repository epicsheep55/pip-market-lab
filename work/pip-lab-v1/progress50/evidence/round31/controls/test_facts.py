"""Synthetic evidence checks and one read-only check of the sealed observations."""
import json
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

_spec = spec_from_file_location("controls_facts", Path(__file__).with_name("facts.py"))
facts = module_from_spec(_spec)
_spec.loader.exec_module(facts)


def sample():
    rows = [dict(principal=500000, migration=True, rug=True, macro=False, veto=True)]
    agreement = dict(observation=facts.SOURCES["steps/impact/Rows.json"],
                     counts=facts.SOURCES["steps/impact/Counts.json"],
                     execution_permitted=False, verified_new_trades=0,
                     cohorts={"all": {"rows": 1}, "guard50": {"rows": 1}})
    counts = dict(rows=agreement["observation"], permission=False, public_only=True,
                  disarmed_checks=2, forward_trades=0, all=dict(reviews=1, size={"500000": 1}),
                  guard50=dict(reviews=1, size={"500000": 1}))
    return rows, agreement, counts


class Provenance(unittest.TestCase):
    def test_sealed_observations(self):
        result = facts.proof()
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual((result["observations"], result["proposed_50c"],
                          result["preliminary_50c"], result["vetoes_50c"]), (56, 19, 7, 19))
        self.assertEqual(result["macro_yes"], 0)
        self.assertEqual(result["both_risk_yes_50c"], 0)
        self.assertEqual(result["missing_approval"], "Macro")

    def test_preliminary_participation_alone(self):
        output = facts._inspect(*sample())
        self.assertEqual(output["preliminary_50c"], 1)
        self.assertEqual(output["both_risk_yes_50c"], 0)
        self.assertIs(output["execution_permitted"], False)

    def test_counterfeit_risk_vote_or_removed_veto(self):
        for changes in (dict(macro=True), dict(veto=False), dict(macro=True, veto=False)):
            rows, agreement, counts = sample()
            rows[0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                facts._inspect(rows, agreement, counts)

    def test_missing_and_mistyped_observation_fields(self):
        for key in ("migration", "rug", "macro", "veto", "principal"):
            for bad in (None, "false", 0.0):
                rows, agreement, counts = sample()
                if bad is None:
                    del rows[0][key]
                else:
                    rows[0][key] = bad
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    facts._inspect(rows, agreement, counts)

    def test_counterfeit_admission_and_trade_count(self):
        for position, key, value in ((1, "execution_permitted", True), (2, "permission", True),
                                     (1, "verified_new_trades", 1), (2, "forward_trades", False),
                                     (2, "disarmed_checks", 1), (2, "public_only", 1)):
            data = sample()
            data[position][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                facts._inspect(*data)

    def test_missing_or_mismatched_summary(self):
        rows, agreement, counts = sample()
        counts["guard50"].pop("reviews")
        with self.assertRaises(ValueError):
            facts._inspect(rows, agreement, counts)
        rows, agreement, counts = sample()
        agreement["cohorts"]["guard50"]["rows"] = 0
        with self.assertRaises(ValueError):
            facts._inspect(rows, agreement, counts)

    def test_wrong_summary_origin(self):
        rows, agreement, counts = sample()
        agreement["observation"] = "0" * 64
        with self.assertRaises(ValueError):
            facts._inspect(rows, agreement, counts)

    def test_unsealed_replacement(self):
        with patch.object(Path, "read_bytes", return_value=b"[]"), self.assertRaises(ValueError):
            facts.proof()


if __name__ == "__main__":
    unittest.main()
