"""Local journal fixtures in memory. No account, external data or disk writes."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from core import outcomes
from core.models import AGENTS, VETOES


NOW = 1_800_000_000
SEVEN = set(VETOES) | set(AGENTS[:6])


def sample(seconds=0, *, mint="hidden-mint", pool="hidden-pool", price=10, age=0, yes=SEVEN, **changes):
    at = NOW + seconds
    row = dict(at=at, mint=mint, source="live", mode="live", event="skip", roster="flip12-v1",
               reference_only=False, faults=[], yes=len(yes), approved=False,
               votes=[dict(agent=a, vote="YES" if a in yes else "NO", confidence=88,
                           reason="hidden-reason") for a in AGENTS],
               vetoes=[a for a in AGENTS if a in VETOES - yes],
               evidence=dict(source="live", mint=mint, pair=pool, observed_at=at - age, price=price))
    return row | changes


def journal(*rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


def read(data, **kw):
    with patch.object(Path, "is_file", return_value=True), patch.object(
            Path, "open", return_value=BytesIO(data)) as opened:
        result = outcomes.review("hidden-file", **kw)
        opened.assert_called_once_with("rb")
        return result


class ReviewTests(unittest.TestCase):
    def test_funnel_and_explicit_fault_status(self):
        exported = sample(1)
        del exported["faults"], exported["reference_only"]
        for v in exported["votes"]:
            del v["confidence"]
        rows = [sample(), exported, sample(2, faults=["hidden-fault"]),
                sample(3, yes=set(AGENTS) - {"RUG_GUARD"}),
                sample(4, yes=set(AGENTS) - {"MACRO_CHIEF"}),
                sample(5, yes=set(AGENTS), approved=True, event="approval")]
        result = read(journal(*rows))
        a = result["all"]
        self.assertEqual((a["checks"], a["mints"], a["both_risks_pass"], a["both_risks_no_faults"]),
                         (6, 1, 4, 2))
        self.assertEqual((a["faults_unknown"], a["faults_present"], a["complete_ballot_fields"]), (1,1,5))
        self.assertEqual((a["ten_or_more_yes"], a["full_fault_free_approvals"]), (3, 1))
        self.assertEqual((a["both_flow_votes"], a["yes_by_role"]["MACRO_CHIEF"]), (6, 5))
        self.assertEqual(a["no_votes_after_both_risks"]["SNIPER_EXEC"], 3)
        self.assertEqual(result["first_per_mint"]["checks"], 1)
        for group in ("near_miss_no_faults", "near_miss_unknown_faults", "full_fault_free_approvals"):
            self.assertEqual(result["mark_moves"]["5m"][group]["anchors"], 1)
        self.assertNotIn("hidden", json.dumps(result))

    def test_wrong_roster_previews_duplicates_and_inconsistent_votes(self):
        duplicate = sample()
        duplicate["votes"][0] = duplicate["votes"][1]
        rows = [sample(source="mock"), sample(mode="mock"), sample(event="preview"), sample(roster="old"),
                sample(yes=set(AGENTS), approved=True, reference_only=True), sample(approved=True),
                sample(vetoes=["RUG_GUARD"]), sample(faults=False), sample(votes=[]), duplicate,
                sample() | {"yes": True}, sample(yes=set(AGENTS), approved=True, faults=["timeout"])]
        result = read(journal(*rows))
        self.assertEqual(result["input"]["excluded"], 4)
        self.assertEqual(result["input"]["malformed"], len(rows) - 4)
        self.assertEqual(result["all"]["checks"], 0)

    def test_watch_only_and_invalid_confidence_are_not_clean_near_misses(self):
        watch = set(AGENTS) - {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
        rows = [sample(yes=watch, reference_only=True)]
        for value in (True, None, 101, -1, 0, 100):
            row = sample()
            row["votes"][0]["confidence"] = value
            rows.append(row)
        result = read(journal(*rows))
        self.assertEqual(result["input"]["malformed"], 4)
        self.assertEqual(result["all"]["reference_only"], 1)
        self.assertEqual(result["mark_moves"]["5m"]["near_miss_no_faults"]["anchors"], 2)

    def test_explicit_amount_conflict_never_becomes_a_clean_ballot(self):
        yes = set(AGENTS)
        base = sample(0, yes=yes, approved=True, event="approval", amount=.42)
        rows = [base, base | {"plan": {"amount": .42}}, base | {"plan": {"amount": .62}}]
        result = read(journal(*rows))
        a = result["all"]
        self.assertEqual((a["recorded_approvals"], a["full_fault_free_approvals"],
                          a["inconsistent_amount"]), (3, 2, 1))

    def test_incomplete_with_explicit_empty_faults_stays_separate(self):
        row = sample()
        del row["reference_only"]
        m = read(journal(row))["mark_moves"]["5m"]
        self.assertEqual(m["near_miss_incomplete"]["anchors"], 1)
        self.assertEqual(m["near_miss_unknown_faults"]["anchors"], 0)
        self.assertEqual(m["near_miss_no_faults"]["anchors"], 0)

    def test_earliest_log_not_best_price_and_both_clocks_start_at_decision(self):
        rows = [sample(age=30), sample(302, price=100, age=3), sample(345, price=21),
                sample(315, price=11, age=15), sample(315, price=90), sample(900, price=8)]
        result = read(journal(*rows))["mark_moves"]
        self.assertEqual(result["5m"]["first_per_mint"]["median_move_pct"], 10)
        self.assertEqual(result["15m"]["first_per_mint"]["mean_move_pct"], -20)
        self.assertEqual(result["15m"]["first_per_mint"]["down"], 1)

    def test_overlapping_anchors_with_reversed_source_times(self):
        rows = [sample(t) for t in (0, 5, 20, 40)]
        rows += [sample(345, price=12, age=15), sample(320, price=99, age=14),
                 sample(310, price=11, age=2), sample(360, price=14, age=20)]
        m = read(journal(*rows))["mark_moves"]["5m"]["all"]
        self.assertEqual((m["matched"], m["up"], m["mean_move_pct"], m["median_move_pct"]),
                         (4, 4, 20, 15))

    def test_conflicting_first_mark_never_replaced_or_invalidated_after_close(self):
        for when in (300, 311, 359, 360):
            rows = [sample(), sample(300, price=11), sample(when, price=8, age=when-300),
                    sample(330, price=90), sample(365)]
            m = read(journal(*rows))["mark_moves"]["5m"]["first_per_mint"]
            self.assertEqual(m["matched"], int(when == 360))
            self.assertEqual(m["median_move_pct"], 10 if when == 360 else None)
            if when == 359:
                earlier = read(journal(*rows), until=NOW+350)["mark_moves"]["5m"]["first_per_mint"]
                self.assertEqual(earlier["median_move_pct"], 10)
        tied = read(journal(sample(), sample(price=3), sample(300, price=8)))
        m = tied["mark_moves"]["5m"]["first_per_mint"]
        self.assertEqual((m["matched"], m["missing_start"]), (0, 1))

    def test_conflicting_nested_identity_at_either_end(self):
        for index in (0, 1):
            for key in ("mint", "pair"):
                rows = [sample(), sample(310, price=12)]
                if key == "pair":
                    rows[index]["pair"] = "hidden-pool"
                rows[index]["evidence"][key] = "other"
                m = read(journal(*rows))["mark_moves"]["5m"]["first_per_mint"]
                self.assertEqual((m["matched"], m["unknown"], m["up"], m["flat"], m["down"]),
                                 (0, 1, 0, 0, 0))
                self.assertIsNone(m["median_move_pct"])

    def test_missing_wrong_pool_mint_stale_and_future_are_unknown(self):
        for row in (sample(300, pool="other"), sample(300, pool=""), sample(300, mint="else"),
                    sample(300, price=0), sample(300, age=-1), sample(300, price=float("inf")),
                    sample(300, evidence={}), sample(300, price=True), sample(300, price=None),
                    sample(300) | {"price": 9}, sample(360, age=60)):
            m = read(journal(sample(), row))["mark_moves"]["5m"]["first_per_mint"]
            self.assertEqual(m["matched"], 0)
            self.assertEqual(m["anchors"], m["unknown"])
            self.assertIsNone(m["mean_move_pct"])
        result = read(journal(sample(age=121), sample(1, age=120), sample(301)))
        self.assertEqual(result["mark_moves"]["5m"]["first_per_mint"]["missing_start"], 1)
        self.assertEqual(result["mark_moves"]["5m"]["all"]["flat"], 1)

    def test_missing_and_late_followups_are_separate(self):
        rows = [sample(0), sample(2, mint="bad", price=None), sample(500, mint="short")]
        m = read(journal(*rows))["mark_moves"]["5m"]["first_per_mint"]
        self.assertEqual((m["unknown"], m["unmatched_incomplete_window"],
                          m["missing_start"], m["unmatched_full_window"]), (3, 1, 1, 1))

    def test_time_split_purges_crossing_followups_and_older_mints(self):
        data = journal(sample(-300), sample(), sample(mint="new"), sample(300),
                       sample(300, mint="new"), sample(1, mint="oldmark", age=2))
        train = read(data, until=NOW)
        self.assertEqual(train["mark_moves"]["5m"]["all"]["matched"], 0)
        test = read(data, since=NOW, until=NOW + 301)
        self.assertEqual(test["all"]["checks"], 5)
        self.assertEqual(test["all"]["fresh_marks"], 4)
        unseen = test["mark_moves"]["5m"]["first_unseen_in_file"]
        self.assertEqual((unseen["anchors"], unseen["matched"]), (2, 1))
        with self.assertRaises(ValueError):
            read(data, since=NOW, until=NOW)

    def test_quote_stages_dont_blame_unavailable_providers(self):
        rows = []
        for status in ("entry unsupported SOL bridge", "exit unsupported SOL bridge · Impact 2.50% exceeds the 1% cap",
                       "Impact 1.02% exceeds the 1% cap on entry · exit quote skipped",
                       "Quote deferred · hidden", "Quote skipped after a failed safety check",
                       "Quote skipped · no verified recent independent sale"):
            rows.append(sample(evidence={"quote_status": status}))
        rows.extend(sample(quote_coverage=True, evidence={"impact_pct": n}) for n in (1, 1.01, None))
        stages = read(journal(*rows))["all"]["quote_stages"]
        self.assertEqual(set(stages), {"unsupported_route", "unsupported_route_and_impact", "entry_over_cap",
                                      "deferred", "safety_skip", "missing_sale", "covered_within_cap",
                                      "covered_over_cap", "covered_unknown_impact"})

    def test_truncation_empty_and_bounds(self):
        self.assertEqual(read(b"")["all"]["checks"], 0)
        data = journal(sample())
        result = read(b"\xff\n" + data + b'{"bad"')
        self.assertEqual((result["input"]["malformed"], result["all"]["checks"]), (2, 1))
        with patch.object(outcomes, "MAX_BYTES", len(data) + 10):
            limited = read(data * 2)
            self.assertTrue(limited["input"]["limited"])
            self.assertEqual(limited["all"]["checks"], 1)
        with patch.object(outcomes, "MAX_LINES", 1):
            self.assertTrue(read(data * 2)["input"]["limited"])
        with patch.object(outcomes, "MAX_LINE", 10):
            self.assertEqual(read(data)["input"]["malformed"], 1)

    def test_cli_unavailable_and_bad_arguments_do_not_echo_input(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr), patch.object(Path, "is_file", return_value=False):
            self.assertEqual(outcomes.main(["hidden-path", "--since", "2026-12-24T00:00:00Z"]), 1)
            for args in (["--until", "hidden-date"], ["--since", "2026-12-24"], ["hidden-extra"]):
                with self.assertRaises(SystemExit) as exited:
                    outcomes.main(["hidden-path", *args])
                self.assertEqual(exited.exception.code, 2)
        self.assertTrue(json.loads(stdout.getvalue())["input"]["unavailable"])
        self.assertNotIn("hidden", stdout.getvalue() + stderr.getvalue())

    def test_success_and_permission_error_expose_no_input_and_respect_read_cap(self):
        row = sample(symbol="hidden-symbol")
        row["evidence"]["quote_status"] = "hidden-text"
        data = journal(row) + b"hidden-broken"
        handle = MagicMock()
        handle.__enter__.return_value.read.return_value = data
        for attempt, code in ((handle, 0), (PermissionError("hidden-path"), 1)):
            stdout, stderr = StringIO(), StringIO()
            with (patch.object(Path, "is_file", return_value=True),
                  patch.object(Path, "open", side_effect=[attempt]), redirect_stdout(stdout), redirect_stderr(stderr)):
                self.assertEqual(outcomes.main(["hidden-path"]), code)
            self.assertNotIn("hidden", stdout.getvalue() + stderr.getvalue())
            self.assertEqual(json.loads(stdout.getvalue())["input"]["unavailable"], code == 1)
        handle.__enter__.return_value.read.assert_called_once_with(outcomes.MAX_BYTES + 1)
