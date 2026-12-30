"""Retained summary checks and synthetic substitutions. No replay."""
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from unittest.mock import patch

spec = spec_from_file_location("controls_41", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


class Reuse(unittest.TestCase):
    def test_pair_reuse(self):
        result = audit.proof()
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual((result["cases"], result["unique_controls"], result["repeated_uses"]),
                         (48, 8, 40))
        self.assertEqual(result["cases_by_micro"], {"0": 24, "200": 24})
        self.assertEqual(len(result["aliases"]), 8)
        for group in result["aliases"].values():
            self.assertEqual(group["rounds"], [25, 27, 29, 31, 35, 37])

    def test_counts_and_losses(self):
        result = audit.proof()
        self.assertEqual(result["wins_by_window"]["full"], dict(control=0, passive=20, cash=18))
        self.assertEqual(result["wins_by_window"]["restart"], dict(control=17, passive=0, cash=0))
        self.assertEqual(result["restart_losses"], 24)
        self.assertEqual(result["wins_by_benchmark"]["control"],
                         dict(wins=17, distinct_keys_beaten=4, repeat_wins=13))
        self.assertEqual(result["wins_by_benchmark"]["passive"],
                         dict(wins=20, distinct_keys_beaten=4, repeat_wins=16))

    def test_exact_difference_survives_display_tie(self):
        groups = audit.proof()["aliases"]
        self.assertEqual([key for key, group in groups.items() if 35 in group["control_wins"]],
                         ["restart|binance|0"])

    def test_mismatched_daily_or_passive_refused(self):
        for field in ("control", "passive"):
            data = audit._read()
            rows = data["ideas/round25/Accounts.csv"]
            rows[0][field] = rows[1][field]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Trial control"):
                audit._audit(data)

    def test_crossed_signal_and_longer_exit_excluded(self):
        data = audit._read()
        filtered = [row for row in data["source/Accounts.csv"]
                    if row["mode"] == "daily" and row["signal"] == row["execution"]]
        self.assertEqual(len(filtered), 8)
        data["source/Accounts.csv"] = list(reversed(filtered))
        self.assertEqual(audit._audit(data), audit.proof())

    def test_swapped_window_feed_or_fee(self):
        for field in ("window", "feed", "micro"):
            data = audit._read()
            rows = data["ideas/round27/Accounts.csv"]
            a = rows[0]
            b = next(r for r in rows if r[field] != a[field])
            a[field], b[field] = b[field], a[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit._audit(data)

    def test_duplicate_source_key(self):
        data = audit._read()
        rows = data["source/Accounts.csv"]
        rows.append(next(r for r in rows if r["signal"] == r["execution"] and r["mode"] == "daily"))
        with self.assertRaisesRegex(ValueError, "repeated"):
            audit._audit(data)

    def test_changed_round_alias(self):
        data = audit._read()
        data["evidence/round39/Evidence.json"]["studies"]["27"]["accounts"] = "ideas/round25/Accounts.csv"
        with self.assertRaisesRegex(ValueError, "alias"):
            audit._audit(data)

    def test_changed_reference(self):
        data = audit._read()
        data["evidence/round39/Evidence.json"]["benchmarks"]["full|kucoin|0"]["passive"] = "7.70"
        with self.assertRaisesRegex(ValueError, "Archived benchmark"):
            audit._audit(data)

    def test_changed_win_count(self):
        data = audit._read()
        data["evidence/round39/Comparison.json"]["35"]["restart"]["control"] = 0
        with self.assertRaisesRegex(ValueError, "comparison"):
            audit._audit(data)

    def test_wrong_fingerprint(self):
        with patch.object(Path, "read_bytes", return_value=b"modified"), self.assertRaises(ValueError):
            audit.proof()


if __name__ == "__main__":
    unittest.main()
