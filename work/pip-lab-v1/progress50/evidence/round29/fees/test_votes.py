"""Python 3.12 -B -I -S test_votes.py. Invented records only."""
from copy import deepcopy
from itertools import permutations, product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from votes import passes


def ballot():
    return dict(veto=False, votes=[dict(agent=role, vote="YES")
                                   for role in ("MIGRATION", "RUG_GUARD", "MACRO_CHIEF")])


class MandatoryVotes(unittest.TestCase):
    def test_all_combinations_in_every_order(self):
        total = matches = 0
        for choices in product(("YES", "NO", "ABSTAIN"), repeat=3):
            voters = ballot()["votes"]
            for voter, choice in zip(voters, choices, strict=True):
                voter["vote"] = choice
            for veto, order in product((False, True), permutations(voters)):
                row = dict(votes=list(order), veto=veto)
                before = deepcopy(row)
                actual = passes(row)
                self.assertIs(actual, choices == ("YES", "YES", "YES") and not veto)
                self.assertEqual(row, before)
                matches += actual
                total += 1
        self.assertEqual((total, matches), (324, 6))

    def test_unrelated_row_fields_have_no_effect(self):
        self.assertIs(passes(dict(ballot(), sample="invented")), True)

    def test_missing_and_malformed_record(self):
        for bad in (None, [], 1, "", {}, {"votes": ballot()["votes"]}, {"veto": False}):
            self.assertRaises(ValueError, passes, bad)

    def test_exact_boolean_veto(self):
        for value in (None, 0, 1, 0.0, "False", "NO", "", [], {}):
            self.assertRaises(ValueError, passes, dict(ballot(), veto=value))

    def test_missing_or_extra_voters(self):
        base = ballot()["votes"]
        for bad in (None, {}, tuple(base), "", [], base[:1], base[:2], base + [base[0]],
                    base + [dict(agent="OTHER", vote="YES")]):
            self.assertRaises(ValueError, passes, dict(ballot(), votes=bad))

    def test_duplicate_voters_even_when_they_agree(self):
        for first, second in permutations(range(3), 2):
            for choice in ("NO", "YES", "ABSTAIN"):
                row = ballot()
                row["votes"][second] = dict(row["votes"][first], vote=choice)
                self.assertRaises(ValueError, passes, row)

    def test_malformed_or_ambiguous_items(self):
        for bad in (None, [], True, ("MIGRATION", "YES"), {}, {"agent": "MIGRATION"},
                    {"vote": "YES"}, dict(agent="MIGRATION", vote="YES", choice="NO"),
                    dict(role="MIGRATION", vote="YES"), dict(agent="MIGRATION", vote="YES", extra=None)):
            row = ballot()
            row["votes"][0] = bad
            self.assertRaises(ValueError, passes, row)

    def test_no_ambiguous_roles(self):
        for name in ("", "OTHER", "migration", "MIGRATION ", "MIGRATΙON", "MIGRATION\n",
                     "RUG GUARD", None, True, 1, [], {}, b"MIGRATION"):
            row = ballot()
            row["votes"][0]["agent"] = name
            self.assertRaises(ValueError, passes, row)

    def test_no_ambiguous_choices(self):
        for choice in ("", "Y", "yes", " YES", "YES\n", "YES/NO", "VETO", "SKIP", "ABSTAIN ",
                       "YΕS", None, True, False, 1, [], {}, b"YES"):
            row = ballot()
            row["votes"][1]["vote"] = choice
            self.assertRaises(ValueError, passes, row)

    def test_negative_or_veto_must_not_hide_invalid_evidence(self):
        for veto, first in product((False, True), ("NO", "ABSTAIN", "YES")):
            row = ballot()
            row["veto"] = veto
            row["votes"][0]["vote"] = first
            row["votes"][-1]["vote"] = "UNKNOWN"
            self.assertRaises(ValueError, passes, row)


if __name__ == "__main__":
    unittest.main()
