"""Offline fixtures only. No wallet, RPC, file chooser or external services."""
import csv
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing, redirect_stdout
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from live import ledger
from live.rpc import TOKEN_2022, TOKEN_PROGRAM, USDC


class LedgerTests(unittest.TestCase):
    def setUp(self):
        # Old larger records must remain exportable. They never authorize
        # new orders. ReceiptIntegrationTests uses the $10 account limits.
        tmp = tempfile.TemporaryDirectory(prefix="ledger-fixture-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "private"
        self.owner = "offline-wallet"
        self.mint = "offline-asset"
        self.signature = "public-signature"
        self.pending = {
            "at": 1_700_000_000.5, "signature": self.signature, "slot": 77, "decimals": 9,
            "minimum": 900_000, "fee": 10_000, "rent": 2_039_280, "token_program": TOKEN_2022,
            "intent": {"action": "BUY", "mint": self.mint, "raw": 25_000_001,
                       "symbol": "=DANGEROUS()", "extra": "untrusted token text"},
            "prior_usdc": 496_123_456,
            "unexpected": "not-to-export",
        }
        self.receipt = {"slot": 80, "blockTime": 1_700_000_001, "fee": 10_000,
                        "success": True, "lamports_delta": -2_049_280,
                        "deltas": {USDC: -25_000_001, self.mint: 987_654_321},
                        "decimals": {USDC: 6, self.mint: 9}, "programs": {self.mint: TOKEN_2022},
                        "extra": "wire-should-not-be-saved"}
        self.snapshot = {
            "sol_price": 110.25, "usdc_price": 1.0, "wallet": self.owner,
            "history": [{"at": 1_700_000_002, "signature": self.signature, "mint": self.mint,
                         "action": "BUY", "usdc_price": 1.001, "pnl": 0}],
            "note": "private-annotation",
        }

    def save(self):
        ledger.archive_receipt(self.root, self.owner, self.pending, self.receipt, self.snapshot)

    def rows(self):
        path, count = ledger.export_receipts(self.root)
        self.assertEqual(path.parent, self.root / "exports")
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(count, len(rows))
        return rows

    def test_exact_units_and_utc_times_no_wallet_or_untrusted_metadata(self):
        self.save()
        row, = self.rows()
        self.assertEqual(row["network"], "solana-mainnet")
        self.assertEqual(row["outcome"], "finalized")
        self.assertEqual(row["signature"], self.signature)
        self.assertEqual(row["token_program"], TOKEN_2022)
        self.assertEqual(row["mint"], self.mint)
        self.assertEqual(row["token_delta"], "0.987654321")
        self.assertEqual(row["usdc_delta"], "-25.000001")
        self.assertEqual(row["sol_delta"], "-0.002049280")
        self.assertEqual(row["fee_sol"], "0.000010000")
        self.assertEqual(row["rent_debit_sol"], "0.002039280")
        self.assertEqual(Decimal(row["fee_usd_estimate"]), Decimal("0.0011025"))
        self.assertEqual(Decimal(row["gross_usd_estimate"]), Decimal("25.025001001"))
        self.assertEqual(row["reserved_utc"], "2023-11-14T22:13:20.500000Z")
        self.assertEqual(row["block_utc"], "2023-11-14T22:13:21.000000Z")
        self.assertEqual(row["recorded_utc"], "2023-11-14T22:13:22.000000Z")
        self.assertEqual(row["book_exit_pnl_usd"], "")
        for key in ("ils_per_usd", "fx_source", "gross_ils", "fee_ils", "tax_cost_basis_ils"):
            self.assertEqual(row[key], "")
        for file in self.root.rglob("*"):
            if file.is_file():
                for forbidden in (self.owner, "496123456", "=DANGEROUS", "untrusted token text",
                                  "not-to-export", "wire-should-not-be-saved", "private-annotation"):
                    self.assertNotIn(forbidden.encode(), file.read_bytes())
                if os.name != "nt":
                    self.assertEqual(file.stat().st_mode & 0o077, 0)

    def test_classic_exit_refund_and_halt(self):
        self.pending.update(halted_stop=True, rent=-2_039_280, minimum=15_200_000)
        del self.pending["token_program"]
        self.pending["intent"].update(raw=987_654_321, action="HARD_STOP")
        self.receipt.update(lamports_delta=2_029_280, deltas={USDC: 15_999_999, self.mint: -987_654_321})
        del self.receipt["programs"]
        self.snapshot["history"][0].update(action="HARD_STOP", pnl=-9.40)
        self.save()
        row, = self.rows()
        self.assertEqual(row["token_program"], TOKEN_PROGRAM)
        self.assertEqual(row["halted_stop"], "yes")
        self.assertEqual(row["sol_delta"], "0.002029280")
        self.assertEqual(row["rent_debit_sol"], "-0.002039280")
        self.assertEqual(row["token_delta"], "-0.987654321")
        self.assertEqual(row["usdc_delta"], "15.999999")
        self.assertEqual(row["book_exit_pnl_usd"], "-9.4")

    def test_failed_receipt_logs_only_fee_and_no_fabricated_marks(self):
        self.receipt.update(success=False, lamports_delta=-10_000, deltas={}, decimals={}, blockTime=None)
        self.snapshot = {}
        self.save()
        self.save()
        row, = self.rows()
        self.assertEqual(row["outcome"], "failed")
        self.assertEqual(row["fee_lamports"], "10000")
        self.assertEqual(row["rent_debit_lamports"], "0")
        self.assertEqual(row["usdc_delta_atomic"], "0")
        self.assertEqual(row["token_delta_atomic"], "0")
        for name in ("block_utc", "usd_per_usdc_mark", "usd_per_sol_mark", "gross_usd_estimate",
                     "token_price_usd_estimate", "fee_usd_estimate", "book_exit_pnl_usd"):
            self.assertEqual(row[name], "")
        self.receipt["deltas"][self.mint] = 1
        with self.assertRaises(ValueError):
            self.save()

    def test_recovery_and_repeat_exports_preserve_first_observation(self):
        self.save()
        self.snapshot = {"sol_price": 175.5, "usdc_price": 0.999}
        del self.receipt["blockTime"]
        self.save()
        p1, count = ledger.export_receipts(self.root)
        p2, count2 = ledger.export_receipts(self.root)
        self.assertNotEqual(p1, p2)
        self.assertEqual(count, 1)
        self.assertEqual(count, count2)
        self.assertEqual(p1.read_bytes(), p2.read_bytes())
        self.assertEqual(self.rows()[0]["usd_per_sol_mark"], "110.25")

    def test_conflicts_keep_original_receipt_and_owner(self):
        self.save()
        original = self.rows()
        for change in ({"slot": 82}, {"blockTime": 1_700_000_003},
                       {"deltas": {USDC: -25_000_001, self.mint: 987_654_322}},
                       {"success": False, "lamports_delta": -10_000, "deltas": {}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ledger.archive_receipt(self.root, self.owner, self.pending,
                                       {**self.receipt, **change}, self.snapshot)
        with self.assertRaises(ValueError):
            ledger.archive_receipt(self.root, "another-wallet", self.pending, self.receipt, self.snapshot)
        self.assertEqual(self.rows(), original)

    def test_invalid_quantity_time_or_metadata_rejected_before_write(self):
        for change in ({"slot": True}, {"slot": 1}, {"fee": 7}, {"fee": False},
                       {"blockTime": "1700000000"}, {"blockTime": -1},
                       {"owner": "another"}, {"signature": "other"}, {"success": None},
                       {"lamports_delta": -1}, {"deltas": {USDC: -25_000_000, self.mint: 123}},
                       {"decimals": {USDC: 6, self.mint: 18}}, {"deltas": {USDC: -25_000_001,
                         self.mint: 987_654_321, "third": 1}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ledger.archive_receipt(self.root, self.owner, self.pending,
                                       {**self.receipt, **change}, self.snapshot)
        for signature in ("=1+1", "+foo", "@link", "-formula", "x\nbad", "../escape", "abc,def", "a"*1000):
            with self.subTest(signature=signature), self.assertRaises(ValueError):
                ledger.archive_receipt(self.root, self.owner, {**self.pending, "signature": signature},
                                       self.receipt, self.snapshot)
        self.snapshot["sol_price"] = float("nan")
        with self.assertRaises(ValueError):
            self.save()
        self.assertFalse(self.root.exists())

    def test_failure_during_export_does_not_expose_partial_or_overwrite_existing_file(self):
        self.save()
        first, _ = ledger.export_receipts(self.root)
        saved = first.read_bytes()
        with patch("live.ledger.os.replace", side_effect=OSError("private-failure")), self.assertRaises(ValueError):
            ledger.export_receipts(self.root)
        self.assertEqual(list(first.parent.iterdir()), [first])
        self.assertEqual(first.read_bytes(), saved)

    def test_corrupt_row_aborts_retry_and_entire_export(self):
        self.save()
        with closing(sqlite3.connect(ledger._database(self.root))) as db, db:
            db.execute("UPDATE receipts SET payload='{}'")
        with self.assertRaises(ValueError):
            self.save()
        with self.assertRaises(ValueError):
            ledger.export_receipts(self.root)
        self.assertFalse(list((self.root/"exports").iterdir()))

    def test_export_revalidates_content_after_checksum(self):
        self.save()
        with closing(sqlite3.connect(ledger._database(self.root))) as db, db:
            row = json.loads(db.execute("SELECT payload FROM receipts").fetchone()[0])
            row["token_delta"] = "-3+7"
            payload = json.dumps(row)
            db.execute("UPDATE receipts SET payload=?, checksum=?", (payload, ledger._hash(payload)))
        with self.assertRaises(ValueError):
            ledger.export_receipts(self.root)

    def test_offline_command_no_data_no_wallet_and_no_private_contents_printed(self):
        with patch("live.session.local_folder", return_value=self.root), \
             patch("live.session.unlock", side_effect=AssertionError()), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ledger.export_command(), 0)
            self.assertFalse(self.root.exists())
            self.save()
            self.assertEqual(ledger.export_command(), 0)
            ledger._database(self.root).write_bytes(b"invalid")
            self.assertEqual(ledger.export_command(), 1)
        for forbidden in (self.signature, self.mint, self.owner):
            self.assertNotIn(forbidden, out.getvalue())

    def test_export_rejects_project_and_redirected_database(self):
        with self.assertRaises(ValueError):
            ledger.export_receipts(Path(ledger.__file__).resolve().parents[1])
        self.save()
        original = ledger._database(self.root)
        try:
            os.link(original, self.root / "bad-link")
        except OSError:
            self.skipTest("Hard links unavailable on this volume")
        with self.assertRaises(ValueError):
            ledger.export_receipts(self.root)

    def test_full_width_units_and_unknown_time(self):
        self.receipt.pop("blockTime")
        self.receipt["deltas"][self.mint] = 2**64 - 1
        self.save()
        row, = self.rows()
        self.assertEqual(row["token_delta_atomic"], "18446744073709551615")
        self.assertEqual(row["token_delta"], "18446744073.709551615")
        self.assertEqual(row["block_utc"], "")

    def test_deleted_or_truncated_archive_is_never_silently_reinitialized(self):
        self.save()
        path = ledger._database(self.root)
        path.unlink()
        for size in (None, 0):
            if size == 0:
                path.touch()
            with self.subTest(size=size), self.assertRaises(ValueError):
                self.save()
            with self.subTest(size=size), self.assertRaises(ValueError):
                ledger.export_receipts(self.root)
            self.assertEqual(path.exists(), size == 0)
            if path.exists():
                self.assertEqual(path.stat().st_size, 0)

    def test_replay_after_commit_before_first_marker_creates_one_row(self):
        with patch.object(Path, "touch", side_effect=OSError("private failure")), self.assertRaises(ValueError):
            self.save()
        self.assertFalse((self.root / ledger._MARKER).exists())
        self.save()
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue((self.root / ledger._MARKER).exists())

    def test_export_streams_beyond_book_window_and_rejects_missing_records(self):
        self.save()
        path = ledger._database(self.root)
        with closing(sqlite3.connect(path)) as db, db:
            row = json.loads(db.execute("SELECT payload FROM receipts").fetchone()[0])
            for i in range(1, 525):
                row["signature"] = f"public-{i}"
                payload = json.dumps(row)
                db.execute("INSERT INTO receipts(signature,payload,checksum) VALUES(?,?,?)",
                           (row["signature"], payload, ledger._hash(payload)))
        rows = self.rows()
        self.assertEqual(len(rows), 525)
        self.assertEqual(rows[0]["signature"], self.signature)
        self.assertEqual(rows[-1]["signature"], "public-524")
        self.assertEqual(len({r["signature"] for r in rows}), 525)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DELETE FROM receipts WHERE n=257")
        with self.assertRaises(ValueError):
            ledger.export_receipts(self.root)

    def test_wrong_program_does_not_create_a_record(self):
        for programs in ({}, {self.mint: TOKEN_PROGRAM}, {self.mint: "unknown"},
                         {self.mint: TOKEN_2022, USDC: TOKEN_2022}):
            with self.subTest(programs=programs), self.assertRaises(ValueError):
                ledger.archive_receipt(self.root, self.owner, self.pending,
                                       {**self.receipt, "programs": programs}, self.snapshot)
        self.assertFalse(self.root.exists())


class ReceiptIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_archive_io_failure_retains_reservation_recovery_applies_once(self):
        from live.admission import Intent
        from live.book import Book
        from live.exchange import Checked
        from live.orders import Journal
        from tests.test_orders import OWNER, MINT, SIG, FEE, RENT, TRADE, MINIMUM, prepared, receipt
        from tests.test_preflight import CASH, SOL, SOL_USD

        for failed in (False, True):
            with self.subTest(failed=failed), tempfile.TemporaryDirectory() as tmp:
                root, now = Path(tmp), time.time()
                balances = {"usdc": CASH, "lamports": SOL, "tokens": {}, "slot": 100}
                book = Book(root / "book.json", OWNER)
                book.observe(balances, {}, now, sol_price=SOL_USD)
                order = Intent(MINT, "TEST", "BUY", TRADE, 1., None, 4, "offline", now)
                check = Checked(prepared(), MINIMUM, 6, now, 1., order, now, reverse_minimum=490_000)
                journal = Journal(root, OWNER)
                journal.reserve(order, check, SIG, balances)
                record = receipt(success=False, deltas={}, lamports_delta=-FEE) if failed else receipt()
                rpc = SimpleNamespace(receipt=AsyncMock(return_value=record))
                with patch("live.ledger.sqlite3.connect", side_effect=sqlite3.OperationalError("disk full")), \
                     self.assertRaises(ValueError):
                    await journal.reconcile(rpc, book)
                journal = Journal(root, OWNER)
                self.assertEqual(journal.pending["signature"], SIG)
                reopened = Book(root / "book.json", OWNER)
                expected = "failed" if failed else "finalized"
                self.assertEqual(await journal.reconcile(rpc, reopened), expected)
                self.assertIsNone(journal.pending)
                self.assertEqual(await journal.reconcile(rpc, reopened), "clear")
                self.assertEqual(reopened.snapshot()["lamports"], SOL - FEE - (0 if failed else RENT))
                target, count = ledger.export_receipts(root)
                self.assertEqual(count, 1)
                with target.open(encoding="utf-8-sig", newline="") as f:
                    row, = csv.DictReader(f)
                self.assertEqual(row["signature"], SIG)
                self.assertEqual(row["outcome"], expected)
                self.assertEqual(row["fee_lamports"], str(FEE))
