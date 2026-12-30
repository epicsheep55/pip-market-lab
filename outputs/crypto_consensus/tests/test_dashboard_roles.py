"""The public dashboard can explain missing evidence without disclosing raw inputs."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.models import AGENTS, ROLE_NAMES
from core.storage import encode, write
from dashboard.health import LEGACY_NAMES, coverage_rows, market_screen
from dashboard.report import report_html
from dashboard.server import recent, snapshot
from tests.test_dashboard import snapshot as fixture, view
from tests.test_server import ballot


def older():
    return ballot(1, symbol="PAST", yes=12, vetoes=[], approved=True,
                  votes=[dict(agent=name, confidence=89, vote="YES", reason="Earlier review")
                         for name in LEGACY_NAMES], social_coverage=True)


class DashboardRoles(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def project(self, *scans, **extra):
        marks = ("change_5m", "liquidity_usd", "volume_5m")
        current = [row | {k: row["evidence"][k] for k in marks} for row in scans]
        data = {"paper": False, "portfolio": {"budget": 10}, "scans": current,
                "role_labels": {"X_SENTIMENT": "private field"}, **extra}
        write(self.root / "status.json", data)
        (self.root / "decisions.jsonl").write_text("\n".join(map(encode, scans)), encoding="utf-8")
        state = snapshot(self.root)["status"]
        rows = recent(self.root)[::-1]
        self.assertEqual(state["scans"], rows)
        self.assertNotIn("private field", json.dumps(state))
        self.assertEqual(state["role_labels"], ROLE_NAMES)
        self.assertEqual(tuple(state["role_labels"]), AGENTS)
        return state

    def test_six_sources_survive_both_history_and_status_independently(self):
        statuses = {
            "X": "No access configured", "Telegram": "Collecting posts",
            "Migration": "Matched on chain", "Creator": "Prior launch confirmed",
            "Entry/exit": "Quote expired", "Volume": "3 prior windows",
        }
        fields = {}
        for prefix, key in zip(("x", "tg", "migration", "dev", "quote", "volume"), statuses):
            fields[prefix + "_status"] = statuses[key]
            fields[prefix + "_coverage"] = prefix in ("migration", "dev", "volume")
        row = ballot(1, **fields, social_coverage=True, x_link="https://x.com/account",
                     tg_link="https://t.me/updates", raw_posts=["private field"],
                     migration_pool="private field", x_authors=["private field"])
        state = self.project(row, sources={**statuses, "private": "private field"})
        self.assertEqual(state["sources"], statuses)
        public, = state["scans"]
        self.assertEqual({k: public[k] for k in fields}, fields)
        self.assertEqual(len(coverage_rows(public)), 6)
        self.assertEqual(sum(ready for _, ready, _ in coverage_rows(public)), 3)
        # No coverage can be inferred from a link or an older merged social score.
        self.assertFalse(public["tg_coverage"])
        self.assertFalse(public["x_coverage"])
        data = fixture() | {"scans": [public], "paper": False, "portfolio": {"budget": 10}}
        page = report_html(data, data["supervisor"])
        self.assertIn("all ten other roles must vote YES", page)
        for text in statuses.values():
            self.assertIn(text, page)
        self.assertIn("3/6 available   Gaps X, Telegram, Entry/exit", view(data, 120, 42))
        compact = view(data, 80, 24)
        self.assertIn("Gaps X, Telegram, Entry/exit", compact)
        self.assertLessEqual(len(compact.splitlines()), 24)

    def test_malformed_coverage_and_untrusted_diagnostics_never_appear(self):
        rows = [ballot(i, x_coverage=1, tg_coverage="true", migration_coverage=[True],
                       x_status=status, tg_status=status, dev_status=status)
                for i, status in enumerate((
                    "Bearer private field", "https://example.org/private field", ["private field"],
                    "secret=private field", "A" * 32 + " private field", "private field\nmore",
                    "private field" + " " * 300, False, None))]
        unsafe = {"X": "key=private field", "Telegram": ["private field"],
                  "Auxiliary": "https://example.org/private field", "Social": "Bearer private field"}
        state = self.project(*rows, sources=unsafe)
        self.assertEqual(state["sources"], {})
        for row in state["scans"]:
            self.assertEqual(coverage_rows(row), [])
        data = fixture() | {"sources": unsafe}
        self.assertNotIn("private field", report_html(data, data["supervisor"]))
        self.assertNotIn("private field", view(data, 140, 42))
        # The reader's fixed authentication failure still explains what to check.
        row, = self.project(ballot(2, x_status="check bearer token", x_coverage=False))["scans"]
        self.assertEqual(row["x_status"], "check X read access")
        self.assertFalse(row["x_coverage"])

    def test_links_must_use_one_canonical_public_path(self):
        links = ["https://x.com/abc_1", "https://x.com/abc_1/status/421",
                 "https://x.com/i/communities/1234567890123456"]
        tg = "https://t.me/example_channel"
        rows = self.project(*(ballot(i, x_link=x, tg_link=tg) for i, x in enumerate(links)))["scans"]
        self.assertEqual([r["x_link"] for r in rows], links)
        for row in rows:
            self.assertEqual(row["tg_link"], tg)
            self.assertEqual(coverage_rows(row), [])
        invalid = ["http://{}/example", "https://{}:443/example", "https://name@{}/example",
                   "https://{}.attack.invalid/example", "https://{}/example?a",
                   "https://{}/example#x", "https://{}/example\n", "https://{}/example/other",
                   "https://{}/intent", "https://{}/share", "https://{}/messages",
                   "https://{}/home", "https://{}/login", "https://{}/example/",
                   "https://{}/+example", "https://{}/%2fexample", "https://{}/../example",
                   "javascript:alert(0)", None, [], 1]
        rows = [ballot(i, x_link=v.format("x.com") if isinstance(v, str) else v,
                       tg_link=v.format("t.me") if isinstance(v, str) else v)
                for i, v in enumerate(invalid)]
        rows += [ballot(100, x_link=tg, tg_link=links[0]),
                 ballot(101, x_link="https://twitter.com/example", tg_link="https://t.me/examplebot")]
        for row in self.project(*rows)["scans"]:
            self.assertNotIn("x_link", row)
            self.assertNotIn("tg_link", row)

    def test_public_audience_and_quotes_do_not_imply_votes_or_data_coverage(self):
        base = ballot(1)
        detail = dict(tg_members=15123, tg_public_status="public member count only",
                      market_context="Two pools listed", quote_check="Jupiter two-way quote checked")
        rows = self.project(base | detail, ballot(2, tg_members=None))["scans"]
        self.assertEqual({k: rows[0][k] for k in detail}, detail)
        self.assertIsNone(rows[1]["tg_members"])
        self.assertEqual(coverage_rows(rows[0]), [])
        self.assertEqual(market_screen(rows[0]), market_screen(base))
        data = fixture() | {"scans": [rows[0]], "paper": False, "portfolio": {"budget": 10}}
        for output in (report_html(data, data["supervisor"]), view(data, 140, 44)):
            self.assertIn("Context only", output)
            self.assertIn("15,123 Telegram members", output)
            self.assertIn(detail["market_context"], output)
            self.assertIn(detail["quote_check"], output)

    def test_context_filters_ids_links_and_invalid_counts(self):
        cases = [("https://untrusted.test/foo", "100"), ("@private", True), ("x.com/profile", []),
                 ("chat_id 100", -1), ("user id 5", 2**31), ("1" * 18, {}), ("A" * 44, 1.5)]
        tokens = [ballot(i, market_context=text, tg_public_status=text, quote_check=text, tg_members=count)
                  for i, (text, count) in enumerate(cases)]
        for row in self.project(*tokens)["scans"]:
            self.assertIsNone(row["tg_members"])
            self.assertNotIn("market_context", row)
            self.assertNotIn("tg_public_status", row)
            self.assertNotIn("quote_check", row)

    def test_legacy_history_preserves_actual_ballot_and_never_recasts_it(self):
        current = ballot(2)
        earlier = older()
        a, b = self.project(earlier, current)["scans"]
        self.assertIs(a["legacy_roles"], True)
        self.assertNotIn("legacy_roles", b)
        self.assertEqual(a["votes"], earlier["votes"])
        self.assertEqual(a["market_screen"]["reason"], "Earlier role set")
        self.assertFalse(market_screen(a)["met"])
        self.assertEqual(coverage_rows(a), [("Social", True, "")])
        data = fixture() | {"scans": [a, b]}
        page = report_html(data, data["supervisor"])
        current_table, old_table = page.split('id="earlier-matrix"')
        self.assertNotIn('data-agent="SOCIAL_SENTIMENT"', current_table)
        self.assertNotIn('data-agent="X_SENTIMENT"', old_table)
        self.assertIn('data-agent="SOCIAL_SENTIMENT"', old_table)
        self.assertEqual(old_table.count("Earlier review"), 12)
        screen = view(data, 120, 42)
        self.assertIn("EARLIER ROLES", screen)
        self.assertIn("SOCIAL_SENTIMENT", screen)
        self.assertNotIn("X Sentiment", screen)


if __name__ == "__main__":
    unittest.main()
