"""In-memory mutations of the two archives. Never opens the published pages."""
from pathlib import Path
from runpy import run_path
import unittest

HERE = Path(__file__).resolve().parent
m = run_path(str(HERE / "audit.py"))


class CompactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = HERE.parent / "archive"
        cls.road = (folder / "Roadmap.txt").read_bytes().decode("utf-8")
        cls.scan = (folder / "ScanReview.txt").read_bytes().decode("utf-8")

    def test_archived_coverage(self):
        result = m["proof"](self.road, self.scan)
        self.assertEqual(len(result["roadmap_widths"]), 14)
        self.assertEqual(len(result["scan_widths"]), 12)
        self.assertEqual(result["roadmap_additional"], 168)
        self.assertEqual((result["scan_views"], result["scan_tested_rows"]), (228, 3948))
        self.assertEqual(result["issues"], [])

    def test_swapped_or_modified_page(self):
        for args in ((self.scan, self.road), (self.road+" ", self.scan), (self.road, self.scan+" ")):
            with self.assertRaises(ValueError):
                m["proof"](*args)

    def test_mobile_layout_and_visibility(self):
        for key in ("width=device-width", "[hidden]{display:none!important}", "min(100%,170px)",
                    "min(100%,162px)", "get('sizeTrail').hidden=i!==0"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m["_static"](self.road.replace(key, ""), self.scan)

    def test_scan_navigation_and_stacking(self):
        for key in ("max-width:660px", "flex-basis:100%", "grid-column:1/4", "button.focus({preventScroll:true})",
                    "links.hidden=!check.length", "#goChanges{display:flex"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m["_static"](self.road, self.scan.replace(key, ""))


if __name__ == "__main__":
    unittest.main()
