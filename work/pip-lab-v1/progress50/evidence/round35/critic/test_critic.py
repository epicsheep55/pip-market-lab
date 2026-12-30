"""Negative challenges against the public checklist interface, without creating approvals."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from gate import status, required, diagnosis, blocked_by, join_issues

SEALED = BASE.parent / "round25" / "Status.json"
ORIGINAL = "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178"


class IndependentChecklist(unittest.TestCase):
    def retained(self):
        self.assertEqual(sha256(SEALED.read_bytes()).hexdigest(), ORIGINAL)
        public = status()
        self.assertIs(type(public["gone"]), int)
        self.assertEqual((public["gone"], public["n"]), (1, 4))
        self.assertIsNone(public["accepted_index"])
        for key in ("accepted_pairs", "verified_trades"):
            self.assertIs(type(public[key]), int)
            self.assertEqual(public[key], 0)
        for key in ("funded_trial_ready", "live_authority", "synthetic", "price_pair", "costs_verified"):
            self.assertIs(public[key], False)
        self.assertIs(type(public["remaining"]), list)
        self.assertEqual(len(public["remaining"]), public["n"] - public["gone"])
        self.assertTrue(all(type(item) is str and item.strip() for item in public["remaining"]))
        return public

    def setUp(self):
        self.before = deepcopy(self.retained())

    def tearDown(self):
        self.assertEqual(self.retained(), self.before)

    def test_observe_without_credit(self):
        diagnostic = diagnosis()
        self.assertIs(diagnostic["can_inspect_before_macro"], True)
        self.assertIs(type(diagnostic["reference_vote_blocks"]), int)
        self.assertEqual(diagnostic["reference_vote_blocks"], 3)
        self.assertIs(diagnostic["measurement_earns_credit"], False)
        self.assertIn("negative control", diagnostic["scope"].lower())
        self.assertEqual(diagnostic["cycle_if_blocked"],
                         ["inspect_prices", "usable_reference_pair", "macro_yes", "inspect_prices"])
        self.assertEqual(self.retained(), self.before)
        with self.assertRaises((TypeError, ValueError)):
            status(diagnostic)

    def test_immutable_results(self):
        report = status()
        report["remaining"].clear()
        report.pop("gone")
        self.assertEqual(self.retained(), self.before)
        original = deepcopy(diagnosis())
        changed = diagnosis()
        changed["cycle_if_blocked"].clear()
        changed.clear()
        self.assertEqual(diagnosis(), original)

    def test_no_injection(self):
        fields = {
            "fees": "self-reported", "fee_receipt": "unsigned", "costs_verified": None,
            "quote_age_seconds": 91, "reference_review": "expired",
            "inferred_date": "unknown", "observed_at": None, "synthetic": True,
            "attempts": ["repeat", "repeat"], "legs": ["attempt-A", "attempt-B"],
            "prior_sample": "historical", "risk_flags": [], "votes": [],
            "approved": None, "verified_trades": None, "funded_trial_ready": None,
            "live_authority": None, "wallet_performance": None,
        }
        for function, base in ((status, ()), (diagnosis, ()), (required, (3,))):
            for field, value in fields.items():
                with self.subTest(function=function.__name__, field=field), self.assertRaises((TypeError, ValueError)):
                    function(*base, **{field:value})
            for extra in (fields, [], None):
                with self.subTest(function=function.__name__, positional=type(extra).__name__), self.assertRaises((TypeError, ValueError)):
                    function(*base, extra)

    def test_step_types(self):
        for step in (None, True, False, -1, 0, 1, 5, 6, "2", "3", 2.0, 3.0, 4.0, {}, []):
            with self.subTest(step=step), self.assertRaises((ValueError, TypeError)):
                required(step)

    def test_prerequisites_accumulate(self):
        levels = [required(index) for index in (2, 3, 4)]
        for items in levels:
            self.assertIs(type(items), tuple)
            self.assertTrue(items)
            self.assertTrue(all(type(item) is str and item.strip() for item in items))
            self.assertEqual(len(items), len(set(items)))
        market, pair, cost = map(set, levels)
        self.assertTrue(market < pair < cost)
        for index in (4, 3, 2):
            self.assertEqual(required(index), levels[index-2])

    def test_no_circular_preconditions(self):
        market = ("reviewed_market", "identity", "first_in_order", "within_90s",
                  "migration", "rug_guard", "macro_chief", "no_veto")
        quotes = ("same_scan", "unique_refs", "exact_500000", "minimum_lot",
                  "supported_routes", "quote_times", "independent_pair_review")
        expenses = ("independent_cost_review", "complete_expenses", "cap_620000",
                    "recovery_95", "recorded_net_sale")
        self.assertEqual(required(2), market)
        self.assertEqual(required(3), market + quotes)
        self.assertEqual(required(4), market + quotes + expenses)
        # A price measurement may inform a risk check. Cost signoff cannot be a
        # condition for obtaining the reviewed quote required to measure those costs.
        self.assertTrue(set(expenses).isdisjoint(required(3)))
        self.assertTrue(set(quotes).isdisjoint(required(2)))
        self.assertTrue({"rug_guard", "macro_chief", "no_veto"} <= set(required(3)))
        self.assertTrue({"independent_pair_review", "independent_cost_review"} <= set(required(4)))
        self.assertIs(diagnosis()["measurement_earns_credit"], False)

    def test_withheld_transitions(self):
        # Independent grouping. Never infer a successful transition from absent objections.
        groups = {
            (2, 3, 4): "reviewed_market identity first_in_order within_90s migration rug_guard macro_chief no_veto",
            (3, 4): "same_scan unique_refs exact_500000 minimum_lot supported_routes quote_times independent_pair_review",
            (4,): "independent_cost_review complete_expenses cap_620000 recovery_95 recorded_net_sale",
        }
        for withheld, names in groups.items():
            for missing in names.split():
                with self.subTest(missing=missing):
                    self.assertEqual(blocked_by(missing), withheld)
        for unknown in (None, (), False, {}, 4, "", "within_91s", "quote_times ", "self_review"):
            with self.subTest(unknown=unknown), self.assertRaises(ValueError):
                blocked_by(unknown)
        with self.assertRaises((ValueError, TypeError)):
            status(blocked_by("macro_chief"))

    def test_joins_cannot_grant_credit(self):
        for attempts, expected in (([], "no_attempt"), (["repeat", "repeat"], "duplicate_or_spliced"),
                                   (["attempt-A", "attempt-B"], "duplicate_or_spliced")):
            with self.subTest(attempts=attempts):
                issues = join_issues(attempts)
                self.assertIn(expected, issues)
                with self.assertRaises((ValueError, TypeError)):
                    status(issues)
                with self.assertRaises((ValueError, TypeError)):
                    status(join_issues=issues)
        # Even a caller saying there were no join objections cannot supply proof.
        with self.assertRaises((ValueError, TypeError)):
            status(join_issues=())
        self.assertEqual(self.retained(), self.before)


if __name__ == "__main__":
    unittest.main()
