"""Synthetic page and ledger tests in an isolated reviewer-owned directory."""
import hashlib
import json
import runpy
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
L = runpy.run_path(str(HERE / "ledger.py"))
SLOT = L["K"]["calendar"]()[0]
SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
T0 = 1798498800000
HEADER = b"epoch,open,high,low,close,volume,turnover\n"
SEAL = "a" * 64


def as_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bar(offset=0):
    return [str(1753401600 + offset * 3600), "10", "12", "13", "9", "3", "33"]


def sample(rows, state="ok", at=0, received=None, symbol="BNB"):
    body = as_bytes({"code": "200000", "data": rows})
    sent = T0 + at * 1250
    record = {
        "symbol": symbol, "page": 0, "start": 1753401600, "stop": 1758585600,
        "path": f"/api/v1/market/candles?symbol={symbol}-USDT&type=1hour&startAt=1753401600&endAt=1758585599",
        "sent": sent, "received": sent + 150 if received is None else received,
        "date": None, "status": 200, "bytes": len(body), "digest": digest(body), "state": state,
        "error": None if state == "ok" else "test", "rows": len(rows) if state == "ok" else 0,
    }
    if state == "stopped":
        record.update(status=None, bytes=0, digest=None)
    return body, record


class PageTests(unittest.TestCase):
    def test_both_directions(self):
        for order in [(0, 1, 2), (2, 1, 0)]:
            with self.subTest(order=order):
                raw, receipt = sample([bar(i) for i in order])
                self.assertEqual(len(L["read_page"](raw, receipt, SLOT)[0]), 3)

    def test_reject_entire_page(self):
        for data in ([bar(), bar(2), bar(1)], [bar(), bar()], [bar(), bar(-1)],
                     [bar(), bar(1440)], [bar(), [*bar(1)[:-2], "0", "11"]],
                     [bar(), [*bar(1)[:-1], "0"]], [bar(), bar(1)[:-1]]):
            with self.subTest(data=data):
                raw, receipt = sample(data, "invalid")
                result, offered, reason = L["read_page"](raw, receipt, SLOT)
                self.assertEqual((result, offered), ({}, len(data)))
                self.assertTrue(reason)
                receipt.update(state="ok", rows=len(data), error=None)
                with self.assertRaisesRegex(ValueError, "accepted invalid page"):
                    L["read_page"](raw, receipt, SLOT)

    def test_no_false_rejection(self):
        raw, receipt = sample([bar()], "invalid")
        with self.assertRaisesRegex(ValueError, "rejected admissible page"):
            L["read_page"](raw, receipt, SLOT)

    def test_turnover_relative_error(self):
        for amount, want in (("27", None), ("39", None), ("26", "-1/27"), ("40", "1/39")):
            candle = L["K"]["candle"]([*bar()[:-1], amount])
            actual = L["delta_for_turnover"](candle)
            self.assertEqual(actual and actual["fraction"], want)

    def test_changed_receipt(self):
        _, receipt = sample([bar()])
        for key, bad in (("page", True), ("sent", T0 + 1250), ("start", 1753401601),
                         ("path", receipt["path"] + "0"), ("stop", 1758585599),
                         ("status", 500), ("bytes", 1_000_001), ("rows", 1441),
                         ("error", "unexpected"), ("digest", "bad")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                L["parse_record"](as_bytes({**receipt, key: bad}), "BNB", 0, SLOT, receipt["path"], None)

    def test_overlap_and_spacing(self):
        _, record = sample([bar()], at=1, symbol="BTC")
        for previous in ({"sent": T0 + 1, "received": T0 + 100}, {"sent": T0, "received": T0 + 1251}):
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                L["parse_record"](as_bytes(record), "BTC", 0, SLOT, record["path"], previous)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=HERE, prefix="synthetic-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for subdir in ("records", "raw"):
            (self.root / subdir).mkdir()
        for ticker in SYMBOLS:
            (self.root / (ticker + ".csv")).write_bytes(HEADER)
        for i, (rows, state) in enumerate((([bar(2), bar()], "ok"), ([bar(), bar()], "invalid"),
                                           ([], "ok"), ([], "stopped"))):
            raw, receipt = sample(rows, state, at=i, symbol=SYMBOLS[i])
            label = SYMBOLS[i] + "-0.json"
            (self.root / "records" / label).write_bytes(as_bytes(receipt))
            if state != "stopped":
                (self.root / "raw" / label).write_bytes(raw)
        self.bnb = self.root / "BNB.csv"
        self.bnb.write_bytes(HEADER + b"1753401600,10,13,9,12,3,33\n1753408800,10,13,9,12,3,33\n")

    def test_missing_tail(self):
        manifest, report = L["capture"](self.root, SEAL)
        self.assertEqual(report["page_counts"], {"ok": 2, "stopped": 1, "unattempted": 59, "invalid": 1})
        self.assertTrue(manifest["stopped"])
        self.assertEqual(manifest["calls"], 4)
        self.assertEqual(manifest["files"]["BNB.csv"], digest(self.bnb.read_bytes()))
        self.assertEqual((report["rows"], report["missing"], report["shared_hours"]), (2, 87526, 0))
        self.assertEqual(report["markets"]["BNB"]["missing_spans"][0][2], 1)

    def test_missing_receipt(self):
        (self.root / "records" / "ETH-0.json").unlink()
        with self.assertRaisesRegex(ValueError, "unexplained omitted attempt"):
            L["capture"](self.root, SEAL)

    def test_extra_attempt(self):
        (self.root / "records" / "TAO-0.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "unexpected receipt"):
            L["capture"](self.root, SEAL)

    def test_changed_body(self):
        path = self.root / "raw" / "BNB-0.json"
        path.write_bytes(path.read_bytes().replace(b'"33"', b'"34"'))
        with self.assertRaisesRegex(ValueError, "changed response bytes"):
            L["capture"](self.root, SEAL)

    def test_fabricated_fill(self):
        self.bnb.write_bytes(self.bnb.read_bytes().replace(
            b"1753408800", b"1753405200,10,13,9,12,3,33\n1753408800"))
        with self.assertRaisesRegex(ValueError, "record 2 differs in epoch"):
            L["capture"](self.root, SEAL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
