"""Offline adversarial copy checks on the archived page pair."""
from pathlib import Path
from runpy import run_path
import unittest

HERE = Path(__file__).resolve().parent
proof = run_path(str(HERE / "audit.py"))["proof"]
ROAD, SCAN = [(HERE.parent / "archive" / (name + ".txt")).read_text(encoding="utf-8-sig")
              for name in ("Roadmap", "ScanReview")]


class CopyChecks(unittest.TestCase):
    def reject(self, page, pairs):
        for old, new in pairs:
            with self.subTest(old=old):
                self.assertIn(old, page)
                modified = page.replace(old, new, 1)
                with self.assertRaises(ValueError):
                    proof(modified, SCAN) if page is ROAD else proof(ROAD, modified)

    def test_saved_scope(self):
        report = proof(ROAD, SCAN)
        self.assertEqual(report["result"]["paper"], "0/100")
        self.assertFalse(report["result"]["live_authority"])
        self.assertTrue(any("size switches" in issue for issue in report["issues"]))
        self.assertTrue(any("saved check intact" in issue for issue in report["issues"]))

    def test_unearned_credit(self):
        self.reject(ROAD, [
            ('"gone": 1', '"gone": 2'), ('"gone": 1', '"gone": true'),
            ('"gone": 0, "n": 100', '"gone": 60, "n": 100'),
            ("None had both risk approvals", "Eight had both risk approvals"),
            ("adds zero new sales", "adds 96 new sales"),
            ("29 Dec · 30 min", "30 Dec · 10 min"),
            ("33 routine refreshes", "34 routine refreshes")])
        self.reject(SCAN, [
            ("All 60 reviews", "Only 59 reviews"),
            ("Risk pass only", "Approved for trading"),
            ("carry no trading permission", "permit trading"),
            ("<h1>Scan review", "<h1>Ready to trade"),
            ("active.rows[i].quote", "active.rows[i].veto"),
            ("g.state==='approved'", "g.state==='usable'")])

    def test_source_and_display_modes(self):
        self.reject(SCAN, [
            ("packet.example:packet.observed", "packet.observed:packet.example"),
            ("hidden=!fictional", "hidden=fictional"),
            ("press('observed',!fictional)", "press('observed',fictional)"),
            ("press('group',grouped)", "press('group',!grouped)"),
            ("()=>show(true)", "()=>show(false)"),
            ("if(packet.observed)show(false)", "if(packet.observed)show(true)"),
            ("if(!grouped){grouped=true", "if(!grouped){grouped=false"),
            ("if(grouped){grouped=false", "if(grouped){grouped=true"),
            ("% fewer lines.", "% complete."),
            ("r.asset,r.pool,r.principal", "r.asset,r.pool"),
            ("q.changed.length&&!timeOnly(q)", "q.changed.length")])

    def test_misdirected_links(self):
        self.reject(ROAD, [('"ScanReview.html"', '"Growth.html"')])
        self.reject(SCAN, [
            ('"Roadmap.html"', '"ScanReview.html"'),
            ("packet.links.fake:packet.links.check", "packet.links.check:packet.links.fake"),
            ("packet.links.contract:packet.links.method", "packet.links.method:packet.links.contract")])


if __name__ == "__main__":
    unittest.main()
