"""Check navigation using only the archived pages and synthetic bad links."""
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import unittest


a = SimpleNamespace(**run_path(str(Path(__file__).with_name("audit.py"))))
road = a._read(a.ARC+"Roadmap.txt")
scan = a._read(a.ARC+"ScanReview.txt")
growth = a.DIR+"Growth.html"


class Navigation(unittest.TestCase):
    def test_archived_pages(self):
        reply = a.proof(road, scan)
        self.assertIn("38 link assignments resolve to 34 local", reply["result"])
        self.assertEqual(reply["issues"], [])

    def test_each_selector_and_step(self):
        pairs = a._bindings(road, False)
        self.assertEqual(len(a.Markup(road).links), 18)
        self.assertEqual(len(a.Markup(scan).links), 3)
        self.assertEqual(len(pairs), 33)
        self.assertEqual(len(a._bindings(scan, True)), 5)
        self.assertEqual(sum(key == "method" for key, _, _ in pairs), 11)
        self.assertEqual([target for key, target, _ in pairs if key == "read"],
                         ["proof", "growth", "handoff", "handoff", "growth", "plan"])

    def test_reversed_modes_or_lost_binding(self):
        with self.assertRaisesRegex(ValueError, "scan mode"):
            a._bindings(scan.replace("links.fake:packet.links.check",
                                     "links.check:packet.links.fake"), True)
        with self.assertRaisesRegex(ValueError, "return"):
            a._bindings(scan.replace("links.home", "links.fake"), True)
        with self.assertRaisesRegex(ValueError, "dynamic"):
            a._bindings(road.replace("links[s.link]", "links.proof"), False)

    def test_changed_archive(self):
        with self.assertRaisesRegex(ValueError, "archived page"):
            a.proof(road, scan.replace("Roadmap.html", "Growth.html"))

    def test_anchors_and_base(self):
        for body in ('<base href="/">', '<a></a>', '<a id="x"></a><a id="x"></a>',
                     '<a id="x"><a id="y"></a></a>'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                a.Markup(body)

    def test_label_and_unexpected_bindings(self):
        for label in ("", "↗", "Click here ↗", "Read more", "Open"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                a._label(label)
        with self.assertRaisesRegex(ValueError, "assignment count"):
            a._bindings(scan+" $('home').href=packet.links.fake;", True)

    def test_fragment_requires_one_exact_id(self):
        pages = {growth: a.Markup('<main id="top"></main>')}
        self.assertEqual(a._resolve("Growth.html#top", pages, pages), growth)
        for suffix in ("#", "#Top", "#missing", "#top#top"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                a._resolve("Growth.html"+suffix, pages, pages)
        pages[growth] = a.Markup('<div id="top"></div><div id="top"></div>')
        with self.assertRaises(ValueError):
            a._resolve("Growth.html#top", pages, pages)

    def test_project_boundary(self):
        self.assertEqual(a._resolve("../../PLAN.md", {"PLAN.md"}, {}), "PLAN.md")
        for href in ("", "https://invalid/", "//invalid/", "file:///PLAN.md",
                     "/PLAN.md", "../../../PLAN.md", "..%2f../PLAN.md", "../../%252e",
                     "../../PLAN.md?query", "../../TASKS.md", "..\\..\\PLAN.md"):
            with self.subTest(href=href), self.assertRaises(ValueError):
                a._resolve(href, {"PLAN.md"}, {})


if __name__ == "__main__":
    unittest.main()
