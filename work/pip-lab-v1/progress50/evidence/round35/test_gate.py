"""Cross-check missing evidence and stale, vetoed or incomplete joins. No affirmative ballot."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gate import status, required, withheld, join_issues, blocked_by, diagnosis, LAB, SOURCES


def vetoed():
    def ref(name):
        return sha256(("negative/" + name).encode()).hexdigest()
    at = 100_000
    common = dict(snapshot_ref=ref("snapshot"), cycle=1, i=2, at_ms=at,
                  asset=1, pool=2, profile="screen74")
    market = dict(common, first=2, market_ms=at, migration_ms=at, dex="pumpswap",
                  confirmed=True, source=True, same_mint=True, same_pool=True, covered=True,
                  votes=[dict(agent=a, vote=v) for a,v in
                         zip(("MIGRATION","RUG_GUARD","MACRO_CHIEF"), ("YES","YES","NO"))],
                  veto=True)
    pair = dict(common, principal=500_000, buy_minimum=10, sale_input=10, sale_minimum=2,
                requested_bps=74, buy_ms=at-12_000, buy_received_ms=at-10_000, sale_ms=at,
                buy_expires_ms=None, sale_expires_ms=None,
                sale_received_ms=at, pair_ref=ref("pair"), buy_ref=ref("buy"), sale_ref=ref("sale"))
    return dict(market=market, pair=pair, cost=None, review_ms=at)


class Integration(unittest.TestCase):
    def test_retained_blockers(self):
        self.assertEqual(withheld(), {
            "2":["reviewed_market"],
            "3":["reviewed_market","independent_pair_review"],
            "4":["reviewed_market","independent_pair_review","independent_cost_review"]})
        self.assertTrue(all(withheld().values()))
        self.assertEqual(tuple(map(len, (required(2),required(3),required(4)))), (8,15,20))

    def test_diagnostic_within_veto(self):
        row = vetoed()
        self.assertEqual(join_issues([row]), ("0.veto_or_votes","0.missing_cost"))
        row["pair"]["sale_input"] += 1
        self.assertEqual(join_issues([row]), ("0.veto_or_votes","0.identity_or_lot","0.missing_cost"))
        row["pair"]["buy_ms"] -= 1
        self.assertIn("0.clock", join_issues([row]))
        self.assertFalse(diagnosis()["measurement_earns_credit"])

    def test_missing_legs_or_expense(self):
        row = vetoed()
        row["cost"] = {"pair_ref":row["pair"]["pair_ref"],"cost_ref":"a"*64,"review_ref":"b"*64}
        self.assertIn("0.cost_link", join_issues([row]))
        row["pair"] = None
        self.assertEqual(join_issues([row]), ("duplicate_or_spliced",))
        row["cost"] = None
        self.assertIn("0.missing_pair", join_issues([row]))
        self.assertEqual(join_issues([]), ("no_attempt",))

    def test_cannot_splice_distinct_reviews(self):
        row = vetoed()
        other = deepcopy(row)
        other["market"]["pool"] = 5
        self.assertEqual(join_issues([other]), ("duplicate_or_spliced",))
        self.assertEqual(join_issues([row,deepcopy(row)]), ("duplicate_or_spliced",))
        row["market"]["first"] = 0
        self.assertEqual(join_issues([row]), ("duplicate_or_spliced",))

    def test_nontransferable_modes(self):
        for key,value in (("profile","rehearsal75"), ("requested_bps",75), ("principal",400_000),
                          ("principal",420_000), ("principal",620_000), ("sale_input",11)):
            row = vetoed()
            row["pair"][key] = value
            self.assertIn("0.identity_or_lot",join_issues([row]))

    def test_explicit_expiry_matches_archived_clock_rule(self):
        name = "execution/round27/quote_guard/rule.py"
        source = (LAB/name).read_bytes()
        self.assertEqual(sha256(source).hexdigest(), SOURCES[name])
        scope = {}
        exec(compile(source, name, "exec"), scope)
        for side in ("buy","sale"):
            for expiry in (None, 99_999, 100_000, 100_001, True, "absent"):
                row = vetoed()
                pair, key = row["pair"], side+"_expires_ms"
                screen = dict(at=100, migration_at=100, buy=dict(at=88,expires_at=None),
                              sale=dict(at=100,expires_at=None))
                receipts = dict(buy=dict(requested_at=88,received_at=90),
                                sale=dict(requested_at=100,received_at=100))
                if expiry == "absent":
                    del pair[key], screen[side]["expires_at"]
                else:
                    pair[key] = expiry
                    screen[side]["expires_at"] = expiry/1000 if type(expiry) is int else expiry
                old = scope["check"](dict(screen=screen,receipts=receipts),100)
                self.assertEqual(bool(old), "0."+side+"_expiry" in join_issues([row]))
                self.assertIn("0.veto_or_votes", join_issues([row]))

    def test_expiry_does_not_hide_market_or_quote_failure(self):
        row = vetoed()
        row["market"]["market_ms"] -= 90_000
        self.assertNotIn("0.market_expired",join_issues([row]))
        row["review_ms"] += 1
        self.assertIn("0.market_expired",join_issues([row]))
        self.assertNotIn("0.clock",join_issues([vetoed()]))
        row["review_ms"] += 48_000
        self.assertIn("0.clock",join_issues([row]))
        self.assertEqual(status()["gone"],1)

    def test_no_substitution_on_malformed_ballot(self):
        row = vetoed()
        row["market"]["votes"].pop()
        row["market"]["covered"] = False
        self.assertEqual(join_issues([row]),("0.market","0.invalid_ballot","0.missing_cost"))
        self.assertEqual(blocked_by("macro_chief"), (2,3,4))
        self.assertEqual(blocked_by("independent_pair_review"), (3,4))
        self.assertEqual(blocked_by("independent_cost_review"), (4,))


if __name__ == "__main__":
    unittest.main()
