"""Python 3.12 -B -I -S test_audit.py. Field names only, no record inputs."""
from itertools import permutations
from pathlib import Path
from runpy import run_path
import unittest

topics = run_path(str(Path(__file__).with_name("audit.py")))["topics"]


class TopicLabels(unittest.TestCase):
    def test_all_pip398_names_and_derived_age(self):
        expected = {
            "dex":"safety", "confirmed":"safety", "source":"safety", "same_mint":"safety",
            "same_pool":"safety", "covered":"safety", "migration":"approval", "rug":"approval",
            "macro":"approval", "veto":"approval", "quote":"route", "route_also":"route",
            "exit_skipped":"route", "quote_reason":"route", "macro_reason":"route", "inferred":"route",
            "base":"safety", "impact_kind":"safety", "band":"safety", "side":"safety",
            "migration_at":None, "freshness":"freshness", "principal":"sizing", "fee":"sizing",
            "amount":"sizing", "back":"sizing", "threshold":"sizing", "ceiling":"sizing",
            "i":"other", "cycle":"other", "asset":"other", "pool":"other", "at":"other",
        }
        self.assertEqual(len(expected),33)
        for name, label in expected.items():
            self.assertEqual(topics([name],False), [label] if label else [], name)

    def test_raw_migration_update_never_implies_freshness(self):
        names = ["migration_at"]
        self.assertEqual(topics(names,False), [])
        self.assertEqual(topics(names,True), ["sizing"])
        self.assertEqual(topics(names+["freshness"],False), ["freshness"])
        self.assertEqual(names, ["migration_at"])

    def test_size_switch_does_not_need_a_comparable_row(self):
        self.assertEqual(topics([],False), [])
        self.assertEqual(topics([],True), ["sizing"])
        self.assertEqual(topics(["principal","threshold","fee"], True), ["sizing"])

    def test_price_changes_stay_visible_with_veto_or_unverified_status(self):
        for k in ("amount","back","fee","threshold","ceiling","principal"):
            names = ["migration_at","confirmed","veto","freshness",k,"quote"]
            self.assertEqual(topics(names,False),["freshness","approval","sizing","route","safety"])

    def test_every_label_order(self):
        for names in permutations(("freshness","macro","back","inferred","source","unlisted")):
            self.assertEqual(topics(names,False),["freshness","approval","sizing","route","safety","other"])

    def test_no_loss_or_duplicate_labels(self):
        names = ["quote_reason","macro_reason","quote","quote","migration_at","other_field","x"]
        saved = names.copy()
        result = topics(names,True)
        self.assertEqual(result, ["sizing","route","other"])
        result.clear()
        self.assertEqual(names,saved)
        self.assertEqual(topics(names,True), ["sizing","route","other"])

    def test_reject_ambiguous_inputs(self):
        for bad in (None, "fee", {}, [False], [None], [""], [" fee"]):
            self.assertRaises(ValueError, topics, bad, False)
        for bad in (None, 0, 1, "yes"):
            self.assertRaises(ValueError, topics, [], bad)


if __name__ == "__main__":
    unittest.main()
