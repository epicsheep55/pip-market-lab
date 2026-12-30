"""Build independent full, empty and stopped synthetic archives for receipt validation."""
import hashlib
import json
import runpy
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
V = runpy.run_path(str(HERE / "review.py"))
ORDER = ["BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"]
START = 1753401600
SENT = 1798498800000
NAMES = ["teams/a/Plan.md", "teams/b/Lock.json"]
PREAMBLE = b"epoch,open,high,low,close,volume,turnover\n"


def digest(body):
    return hashlib.sha256(body).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        package = tempfile.TemporaryDirectory(dir=HERE, prefix="fixture-")
        self.addCleanup(package.cleanup)
        self.base = Path(package.name).resolve()
        self.root = self.base / "market"
        (self.root / "raw").mkdir(parents=True)
        (self.root / "records").mkdir()
        for item in NAMES:
            (self.base / item).parent.mkdir(parents=True)
            (self.base / item).write_bytes(b"synthetic test")
        for name in ("Plan.md", "collect.py", "tests.py"):
            (self.root / name).write_bytes(b"never executed")
        self.hash = digest(b"never executed")
        self.freeze = {
            "time": SENT - 10, "files": {x: self.hash for x in ("collect.py", "tests.py", "Plan.md")},
            "protocols": {name: digest(b"synthetic test") for name in NAMES},
        }
        (self.root / "Freeze.json").write_bytes(encode(self.freeze))

    def create(self, mode):
        records = {}
        content = {name: bytearray(PREAMBLE) for name in ORDER}
        calls = 1 if mode == "stopped" else 63
        for i in range(calls):
            page, ix = divmod(i, 7)
            ticker = ORDER[ix]
            name = f"{ticker}-{page}.json"
            lower = START + 5184000 * page
            upper = lower + (5184000 if page < 8 else 3542400)
            data = []
            if mode == "full":
                for t in range(lower, upper, 3600):
                    data.append([str(t), "10.0", "1.2e1", "13", "9", "3", "33"])
                    content[ticker].extend(f"{t},10.0,13,9,1.2e1,3,33\n".encode("ascii"))
            body = encode({"code": "200000", "data": data[::-1]})
            receipt = {
                "symbol": ticker, "page": page, "start": lower, "stop": upper,
                "path": (f"/api/v1/market/candles?symbol={ticker}-USDT&type=1hour"
                         f"&startAt={lower}&endAt={upper-1}"),
                "sent": SENT + i * 1300, "received": SENT + i * 1300 + 200,
                "date": None, "status": 200, "bytes": len(body), "digest": digest(body),
                "state": "ok", "error": None, "rows": len(data),
            }
            if mode == "stopped":
                receipt.update(status=429, bytes=3, digest=digest(b"err"), state="stopped",
                               error="quota", rows=0)
            else:
                (self.root / "raw" / name).write_bytes(body)
            (self.root / "records" / name).write_bytes(encode(receipt))
            records[name] = digest(encode(receipt))
        for ticker in ORDER:
            (self.root / (ticker + ".csv")).write_bytes(content[ticker])
        self.manifest = {
            "records": records, "seal": digest(encode(self.freeze)), "calls": calls,
            "stopped": mode == "stopped", "missing": {t: 0 if mode == "full" else 12504 for t in ORDER},
            "files": {t + ".csv": digest(content[t]) for t in ORDER},
        }
        (self.root / "Manifest.json").write_bytes(encode(self.manifest))

    def review(self):
        return V["evidence"](self.root, self.base, NAMES, self.hash)

    def test_complete(self):
        self.create("full")
        data = self.review()
        self.assertEqual((data["rows"], data["missing"], data["shared_hours"]), (87528, 0, 12504))
        self.assertEqual(data["raw_matched"], 63)
        self.assertEqual(data["min_start_spacing_ms"], 1300)
        self.assertFalse(data["needs_turnover_review"])

    def test_empty_success(self):
        self.create("empty")
        data = self.review()
        self.assertEqual((data["rows"], data["missing"], data["shared_hours"]), (0, 87528, 0))
        self.assertEqual(data["page_counts"]["ok"], 63)
        self.assertFalse(data["complete_coverage"])

    def test_error_without_body(self):
        self.create("stopped")
        data = self.review()
        self.assertEqual(data["page_counts"]["unattempted"], 62)
        self.assertEqual(data["raw_matched"], 0)
        self.assertFalse(data["all_raw_reproduced"])

    def test_manipulated_receipt(self):
        self.create("stopped")
        for key, val in (("calls", True), ("stopped", 1), ("seal", "a"*64), ("files", {}),
                         ("records", {}), ("missing", {"BNB": 12504})):
            (self.root / "Manifest.json").write_bytes(encode({**self.manifest, key: val}))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "independent result differs"):
                self.review()

    def test_late_freeze(self):
        self.create("stopped")
        self.freeze["time"] = SENT + 1
        self.manifest["seal"] = digest(encode(self.freeze))
        (self.root / "Freeze.json").write_bytes(encode(self.freeze))
        (self.root / "Manifest.json").write_bytes(encode(self.manifest))
        with self.assertRaisesRegex(ValueError, "precedes freeze"):
            self.review()

    def test_changed_protocol(self):
        self.create("stopped")
        (self.base / NAMES[0]).write_bytes(b"changed after freeze")
        with self.assertRaisesRegex(ValueError, "independent result differs"):
            self.review()


if __name__ == "__main__":
    unittest.main(verbosity=2)
