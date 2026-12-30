"""Offline journal and transport tests. No keypair, signed bytes or network."""

import asyncio
import base64
import json
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx

from live.admission import Blocked, Intent
from live.book import Book, MICRO, TP1, TP2
from live.exchange import Checked
from live.orders import Journal, _broadcast, submit
from live.preflight import Prepared
from live.rpc import TOKEN_PROGRAM, TOKEN_2022, USDC
from tests.test_preflight import CASH, FEE, RENT, SOL, SOL_USD


OWNER, MINT, SIG = "test-owner", "test-asset", "fake-public-reference"
SLOT = 110
PAYLOAD = b"invalid mock wire bytes"
# Half a USDC at par. Six-decimal fake token is worth one USD at entry.
TRADE, MINIMUM = 500_000, 480_000
SALE, SALE_FLOOR = 400_000, 380_000


class MockTransaction:
    """A transaction-shaped object used in place of the signing library."""
    signatures = [SIG]

    def __init__(self, message, signers):
        self.message, self.signers = message, signers

    def sanitize(self):
        assert len(self.signers) == 1

    def verify_and_hash_message(self):
        assert self.signers[0].pubkey() == self.message.account_keys[0]

    def __bytes__(self):
        return PAYLOAD


def prepared(payer=OWNER, signatures=1, **kwargs):
    msg = SimpleNamespace(account_keys=[payer], header=SimpleNamespace(num_required_signatures=signatures))
    base = Prepared(msg, last_height=200, fee=FEE, rent=RENT, output=TRADE, slot=SLOT)
    return replace(base, **kwargs)


def receipt(**kwargs):
    return {"slot": 112, "fee": FEE, "lamports_delta": -FEE - RENT, "success": True,
            "deltas": {USDC: -TRADE, MINT: TRADE}, "decimals": {USDC: 6, MINT: 6},
            **kwargs}


class JournalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="offline-order-test-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.j = Journal(self.folder, OWNER)
        self.path = self.folder / "book.json"
        self.book = Book(self.path, OWNER)
        self.b = {"usdc": CASH, "lamports": SOL, "tokens": {}, "slot": 100}
        self.now = time.time()
        self.book.observe(self.b, {}, self.now, sol_price=SOL_USD)
        self.order = Intent(MINT, "TEST", "BUY", TRADE, 1.0, None, 4, "run-test", self.now)
        self.checked = Checked(prepared(), MINIMUM, 6, self.now, 1.0, self.order, self.now,
                               reverse_minimum=490_000)
        self.rpc = SimpleNamespace(
            call=AsyncMock(return_value=125), balances=AsyncMock(return_value={**self.b, "slot": 400}),
            receipt=AsyncMock(return_value=None),
        )
        self.signer = SimpleNamespace(pubkey=lambda: OWNER)
        self.ages = ((self.now, 30),)
        self.recheck = AsyncMock(return_value=self.ages)
        self.tx = self.enterContext(patch("live.orders.VersionedTransaction", side_effect=MockTransaction))
        self.broadcast = self.enterContext(patch("live.orders._broadcast", new_callable=AsyncMock))

    def reserve(self):
        self.j.reserve(self.order, self.checked, SIG, self.b)

    async def test_recheck_uses_recorded_usdc_rate_before_signing(self):
        self.book.observe(self.b, {}, self.now + .1, sol_price=SOL_USD, usdc_price=.995)
        with self.assertRaisesRegex(Blocked, "USD notional"):
            await self.send()
        self.tx.assert_not_called()
        self.broadcast.assert_not_called()

    async def send(self):
        return await submit(self.rpc, self.book, self.j, self.signer, self.order,
                            self.checked, self.b, self.recheck)

    async def test_signer_enforces_new_size_and_combined_cost_boundaries(self):
        self.assertEqual(self.book.snapshot()["equity"], 10)
        # The actual $0.0462648385 network cost leaves 953735 whole USDC
        # atomic units under $1. Legacy $25 and $50 entries must also fail.
        for qty in (499_999, 953_736, 1_000_000, 1_000_001, 25_000_000, 50_000_000):
            self.order = replace(self.order, raw=qty)
            self.checked = replace(self.checked, order=self.order, prepared=prepared(output=qty),
                                   minimum=qty, reverse_minimum=qty)
            with self.subTest(qty=qty), self.assertRaises(Blocked):
                await self.send()
        self.tx.assert_not_called()
        self.broadcast.assert_not_awaited()
        self.order = replace(self.order, raw=953_735)
        self.checked = replace(self.checked, order=self.order, prepared=prepared(output=953_735),
                               minimum=953_735, reverse_minimum=953_735)
        self.assertEqual(await self.send(), SIG)
        self.broadcast.assert_awaited_once()

    async def test_signer_cannot_use_missing_or_inadequate_reverse_floor(self):
        for minimum in (None, True, 0, -1, 2**64, 490000., "490000", 475_000, 479_235):
            self.checked = replace(self.checked, reverse_minimum=minimum)
            with self.subTest(minimum=minimum), self.assertRaises(Blocked):
                await self.send()
        self.tx.assert_not_called()
        self.broadcast.assert_not_awaited()
        self.assertIsNone(self.j.pending)
        self.checked = replace(self.checked, reverse_minimum=479_236)
        self.assertEqual(await self.send(), SIG)

    async def test_changed_fee_valuation_blocks_signing_and_final_broadcast(self):
        self.checked = replace(self.checked, reverse_minimum=479_236)
        original = self.book.snapshot
        for step in ("sign", "broadcast"):
            rate = SOL_USD

            def update_mark(_):
                nonlocal rate
                if step == "sign" or self.j.pending:
                    # One cent per SOL makes the same quote fall below 95%.
                    rate = 59.67
                return self.ages

            self.recheck.side_effect = update_mark
            with patch.object(self.book, "snapshot", side_effect=lambda: {**original(), "sol_price": rate}):
                with self.subTest(step=step), self.assertRaisesRegex(Blocked, "95%"):
                    await self.send()
            self.broadcast.assert_not_awaited()
            if step == "sign":
                self.tx.assert_not_called()
                self.assertIsNone(self.j.pending)
            else:
                self.tx.assert_called_once()
                self.assertEqual(self.j.pending["signature"], SIG)

    def test_identity_missing_marker_and_damaged_journal(self):
        self.reserve()
        with self.assertRaises(Blocked):
            Journal(self.folder, "different")
        before = self.j.path.read_bytes()
        data = json.loads(before)
        data["data"]["pending"]["minimum"] = 1
        for payload in (b"", b"{", b"null", json.dumps(data).encode()):
            self.j.path.write_bytes(payload)
            with self.assertRaises(Blocked):
                Journal(self.folder, OWNER)
            with self.assertRaises(Blocked):
                self.j.available(self.order)
        self.j.path.unlink()
        with self.assertRaises(Blocked):
            Journal(self.folder, OWNER)
        self.j.path.write_bytes(before)
        self.j.marker.unlink()
        with self.assertRaises(Blocked):
            Journal(self.folder, OWNER)

    async def test_reserves_before_only_broadcast_and_never_books_early(self):
        async def verify(rpc, raw, sig, slot):
            self.assertIs(rpc, self.rpc)
            self.assertEqual((raw, sig, slot), (PAYLOAD, SIG, SLOT))
            self.assertEqual(Journal(self.folder, OWNER).pending["signature"], SIG)
            self.assertEqual(self.recheck.await_count, 2)
            self.assertEqual(self.book.held(), [])
        self.broadcast.side_effect = verify
        self.assertEqual(await self.send(), SIG)
        self.assertNotIn(PAYLOAD, self.j.path.read_bytes())
        self.assertNotIn(base64.b64encode(PAYLOAD), self.j.path.read_bytes())
        self.assertEqual(self.book.snapshot()["history"], [])
        with self.assertRaises(Blocked):
            await self.send()
        self.broadcast.assert_awaited_once()
        self.tx.assert_called_once()

    async def test_ambiguous_timeout_cannot_automatically_retransmit_after_restart(self):
        self.broadcast.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            await self.send()
        self.j = Journal(self.folder, OWNER)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "pending")
        self.rpc.receipt.assert_awaited_once_with(SIG, OWNER)
        self.order = replace(self.order, cycle=5, run="new-run")
        self.checked = replace(self.checked, order=self.order)
        with self.assertRaises(Blocked):
            await self.send()
        self.broadcast.assert_awaited_once()
        self.assertEqual(self.book.held(), [])

    async def test_no_send_after_failed_reservation_write(self):
        with patch("live.orders.os.fsync", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                await self.send()
        self.broadcast.assert_not_awaited()
        self.assertIsNotNone(Journal(self.folder, OWNER).pending)

    async def test_preorder_sync_failure_blocks_signing_before_reservation(self):
        with patch("live.book.fsync", side_effect=OSError("no disk")), self.assertRaises(OSError):
            await self.send()
        self.tx.assert_not_called()
        self.broadcast.assert_not_called()
        self.assertIsNone(self.j.pending)

    async def test_receipt_sync_failure_keeps_pending_and_retries_without_rebooking(self):
        self.reserve()
        self.rpc.receipt.return_value = receipt()
        with patch("live.book.fsync", side_effect=OSError("no disk")), self.assertRaises(OSError):
            await self.j.reconcile(self.rpc, self.book)
        self.j, self.book = Journal(self.folder, OWNER), Book(self.path, OWNER)
        self.assertEqual(self.j.pending["signature"], SIG)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(len(self.book.snapshot()["history"]), 1)
        self.assertEqual(self.book.snapshot()["cash"], (CASH - TRADE) / MICRO)
        self.broadcast.assert_not_awaited()

    async def test_wallet_and_intent_binding_before_signing(self):
        for altered in (
            replace(self.checked, prepared=prepared(payer="different")),
            replace(self.checked, prepared=prepared(signatures=2)),
            replace(self.checked, order=replace(self.order, raw=TRADE + 1)),
            replace(self.checked, order=replace(self.order, mint="different")),
            replace(self.checked, order=replace(self.order, action="HARD_STOP")),
            replace(self.checked, prepared=prepared(fee=50_001)),
            replace(self.checked, prepared=prepared(rent=5_000_001)),
            replace(self.checked, started=self.now - 21),
            replace(self.checked, started=self.now + 86400),
        ):
            with self.subTest(check=altered), self.assertRaises(Blocked):
                await submit(self.rpc, self.book, self.j, self.signer, self.order, altered,
                             self.b, self.recheck)
        self.signer.pubkey = lambda: "different"
        with self.assertRaises(Blocked):
            await self.send()
        self.tx.assert_not_called()
        self.broadcast.assert_not_awaited()
        self.assertIsNone(self.j.pending)

    async def test_rejects_blockhash_near_expiry_or_inconsistent_height(self):
        for height in (19, 189, 200, 201, True, 120.0):
            self.rpc.call.return_value = height
            with self.subTest(height=height), self.assertRaises(Blocked):
                await self.send()
        self.tx.assert_not_called()
        self.broadcast.assert_not_awaited()

    async def test_recheck_stops_before_signing_or_after_reservation(self):
        self.recheck.side_effect = Blocked("disarmed")
        with self.assertRaises(Blocked):
            await self.send()
        self.tx.assert_not_called()
        self.assertIsNone(self.j.pending)
        self.recheck.side_effect = [self.ages, Blocked("disarmed")]
        with self.assertRaises(Blocked):
            await self.send()
        self.tx.assert_called_once()
        self.assertEqual(self.j.pending["signature"], SIG)
        self.broadcast.assert_not_awaited()

    async def test_missing_reservation_at_final_recheck_prevents_send(self):
        def erase_mock_record(order):
            if self.j.pending:
                self.j.path.unlink()
            return self.ages
        self.recheck.side_effect = erase_mock_record
        with self.assertRaises(Blocked):
            await self.send()
        self.broadcast.assert_not_awaited()
        with self.assertRaises(Blocked):
            Journal(self.folder, OWNER)

    async def test_replaced_signature_during_final_recheck_prevents_send(self):
        def replace_mock_record(order):
            if self.j.pending:
                change = {**self.j.pending, "signature": "other-fake-reference"}
                self.j._write({**self.j.data, "pending": change})
            return self.ages
        self.recheck.side_effect = replace_mock_record
        with self.assertRaises(Blocked):
            await self.send()
        self.broadcast.assert_not_awaited()

    async def test_expired_quote_after_reservation(self):
        # Advance only the order module's wall clock, never the test event loop.
        with patch("live.orders.time", new=SimpleNamespace(time=Mock(return_value=self.now))) as timer:
            def advance(order):
                if self.j.pending:
                    timer.time.return_value = self.now + 22
                return self.ages
            self.recheck.side_effect = advance
            with self.assertRaises(Blocked):
                await self.send()
        self.broadcast.assert_not_awaited()
        self.assertEqual(self.j.pending["signature"], SIG)

    async def test_cancelled_submission_retains_uncertain_record(self):
        self.broadcast.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.send()
        self.assertIsNotNone(Journal(self.folder, OWNER).pending)

    async def test_age_window_rechecked_after_sync_before_sign_and_broadcast(self):
        clock = SimpleNamespace(time=Mock(return_value=self.now))
        boundary = ((self.now - 120, 120),)
        with patch("live.orders.time", new=clock):
            for invalid in ((), None, ((self.now + .01, 30),), ((self.now - 120.01, 120),)):
                self.recheck.return_value = invalid
                with self.subTest(invalid=invalid), self.assertRaisesRegex(Blocked, "evidence expired at signing"):
                    await self.send()
            self.tx.assert_not_called()
            self.assertIsNone(self.j.pending)
            self.recheck.return_value = boundary
            load = self.j._load
            def slow_last_read():
                data = load()
                if self.recheck.await_count == 2:
                    clock.time.return_value = self.now + .01
                return data
            self.recheck.reset_mock()
            with patch.object(self.j, "_load", side_effect=slow_last_read), \
                 self.assertRaisesRegex(Blocked, "evidence expired before broadcast"):
                await self.send()
        self.tx.assert_called_once()
        self.broadcast.assert_not_awaited()
        self.assertEqual(self.j.pending["signature"], SIG)

    async def test_original_observation_cannot_expire_at_either_submission_boundary(self):
        self.order = replace(self.order, observed_at=self.now - 90)
        self.checked = replace(self.checked, order=self.order)
        clock = SimpleNamespace(time=Mock(return_value=self.now + .001))
        with patch("live.orders.time", new=clock):
            with self.assertRaisesRegex(Blocked, "evidence expired at signing"):
                await self.send()
            self.tx.assert_not_called()
            clock.time.return_value = self.now
            def expire_after_sync(order):
                if self.j.pending:
                    clock.time.return_value = self.now + .001
                return self.ages
            self.recheck.side_effect = expire_after_sync
            with self.assertRaisesRegex(Blocked, "evidence expired before broadcast"):
                await self.send()
        self.tx.assert_called_once()
        self.broadcast.assert_not_awaited()
        self.assertEqual(self.j.pending["signature"], SIG)

    async def test_reconcile_uses_actual_output_once_then_protects_same_batch(self):
        self.reserve()
        self.rpc.receipt.return_value = receipt()
        self.j = Journal(self.folder, OWNER)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(self.book.snapshot()["positions"][0]["raw"], TRADE)
        self.assertEqual(self.book.snapshot()["history"][0]["signature"], SIG)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "clear")
        self.rpc.receipt.assert_awaited_once_with(SIG, OWNER)
        self.assertIsNone(self.j.pending)
        with self.assertRaises(Blocked):
            self.j.available(self.order)
        self.j.available(replace(self.order, cycle=5))
        self.broadcast.assert_not_awaited()

    async def test_crash_after_fill_before_completion_does_not_double_credit(self):
        self.reserve()
        self.rpc.receipt.return_value = receipt()
        with patch.object(self.j, "_write", side_effect=OSError("interrupted flush")):
            with self.assertRaises(OSError):
                await self.j.reconcile(self.rpc, self.book)
        self.j, self.book = Journal(self.folder, OWNER), Book(self.path, OWNER)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(len(self.book.snapshot()["history"]), 1)
        self.assertEqual(self.book.snapshot()["cash"], (CASH - TRADE) / MICRO)
        self.assertEqual(self.book.snapshot()["positions"][0]["raw"], TRADE)
        log = [json.loads(line) for line in self.j.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["signature"], r["event"]) for r in log], [(SIG, "finalized")])
        self.assertIsNone(self.j.pending)

    async def test_reconcile_blocks_changed_wallet_before_lookup(self):
        self.reserve()
        with self.assertRaises(Blocked):
            await self.j.reconcile(self.rpc, SimpleNamespace(owner="other"))
        self.rpc.receipt.assert_not_awaited()
        self.assertIsNotNone(self.j.pending)

    async def test_mismatched_receipts_block_without_consuming_pending_order(self):
        self.reserve()
        for mismatch in (
            receipt(slot=109), receipt(fee=FEE + 1), receipt(lamports_delta=-FEE - RENT - 1),
            receipt(decimals={USDC: 6, MINT: 9}),
            receipt(deltas={USDC: -TRADE, MINT: MINIMUM - 1}),
            receipt(deltas={USDC: -TRADE - 1, MINT: TRADE}),
            receipt(deltas={USDC: -TRADE, MINT: TRADE, "unrelated": -1}),
            receipt(signature="different"), receipt(owner="different"),
            receipt(success=False), receipt(success=False, deltas={}, lamports_delta=-FEE - 1),
        ):
            self.rpc.receipt.return_value = mismatch
            with self.subTest(receipt=mismatch), self.assertRaises((Blocked, ValueError)):
                await self.j.reconcile(self.rpc, self.book)
            self.assertEqual(self.j.pending["signature"], SIG)
            self.assertEqual(self.book.snapshot()["history"], [])
            self.assertEqual(self.book.snapshot()["cash"], CASH / MICRO)

    async def test_clean_failed_receipt_never_books_a_trade(self):
        self.reserve()
        self.rpc.receipt.return_value = receipt(success=False, deltas={}, lamports_delta=-FEE)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "failed")
        self.assertEqual(self.book.held(), [])
        self.assertIsNone(self.j.pending)
        with self.assertRaises(Blocked):
            self.j.available(self.order)
        self.broadcast.assert_not_awaited()

    def halted_sale(self):
        self.book.apply("earlier", MINT, "TEST", "BUY", receipt(), self.now)
        self.b.update(lamports=SOL - RENT - FEE, usdc=7_400_000,
                      slot=113, tokens={MINT: {"raw": TRADE, "decimals": 6}})
        now = time.time()
        self.book.observe(self.b, {MINT: .8}, now, sol_price=SOL_USD)
        self.order = Intent(MINT, "TEST", "HARD_STOP", TRADE, .8, 6, observed_at=now,
                            token_program=TOKEN_PROGRAM)
        self.checked = replace(self.checked, prepared=prepared(rent=0, slot=114),
                               minimum=SALE_FLOOR, order=self.order, reverse_minimum=None, reference=.8, reference_at=now)
        self.rpc.receipt.return_value = receipt(slot=115, deltas={USDC: SALE, MINT: -TRADE},
                                                lamports_delta=-FEE)

    def profit_sale(self):
        self.book.apply("initial", MINT, "TEST", "BUY", receipt(), self.now)
        self.b.update(lamports=SOL - RENT - FEE, usdc=CASH - TRADE,
                      slot=113, tokens={MINT: {"raw": TRADE, "decimals": 6}})
        now = time.time()
        self.book.observe(self.b, {MINT: 1.35}, now, sol_price=SOL_USD)
        self.assertEqual(self.book.exits(now)[0]["action"], TP1)
        self.order = Intent(MINT, "TEST", TP1, TRADE // 2, 1.35, 6, observed_at=now)
        self.checked = replace(self.checked, prepared=prepared(rent=0, slot=114, output=382_871),
                               minimum=380_000, order=self.order, reverse_minimum=None,
                               reference=1.55, reference_usd=1.55, reference_at=now)
        self.rpc.receipt.return_value = receipt(slot=115, deltas={USDC: 380_000, MINT: -TRADE // 2},
                                                lamports_delta=-FEE)

    async def test_partial_sale_peak_survives_restart_and_replay_exactly_once(self):
        self.profit_sale()
        await self.send()
        self.assertEqual(self.j.pending["verified_exit_usd"], 1.55)
        self.assertEqual(self.book.snapshot()["positions"][0]["high"], 1.35)
        self.book, self.j = Book(self.path, OWNER), Journal(self.folder, OWNER)
        with patch("live.orders.archive_receipt", side_effect=ValueError("interrupted")), \
             self.assertRaisesRegex(ValueError, "interrupted"):
            await self.j.reconcile(self.rpc, self.book)
        self.book, self.j = Book(self.path, OWNER), Journal(self.folder, OWNER)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "clear")
        self.assertEqual(len(self.book.snapshot()["history"]), 2)
        self.assertEqual(self.book.snapshot()["positions"][0]["high"], 1.55)
        self.b.update(slot=116, usdc=self.b["usdc"] + 380_000, lamports=self.b["lamports"] - FEE,
                      tokens={MINT: {"raw": TRADE // 2, "decimals": 6}})
        now = time.time()
        self.book.observe(self.b, {MINT: 1.35}, now, sol_price=SOL_USD)
        self.assertEqual(self.book.exits(now), [dict(mint=MINT, raw=TRADE // 2, action="TRAILING_STOP")])
        self.broadcast.assert_awaited_once()

    async def test_legacy_partial_sale_replays_without_new_peak(self):
        self.profit_sale()
        self.reserve()
        self.j.pending.pop("verified_exit_usd")
        self.j._write(self.j.data)
        self.book, self.j = Book(self.path, OWNER), Journal(self.folder, OWNER)
        with patch.object(self.book, "apply", wraps=self.book.apply) as apply:
            self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
            self.assertNotIn("verified_exit_usd", apply.call_args.kwargs)
        self.assertEqual(self.book.snapshot()["positions"][0]["high"], 1.35)
        self.broadcast.assert_not_awaited()

    async def test_failed_profit_sale_keeps_peak_quantity_and_tier_across_restart(self):
        self.profit_sale()
        before = self.book.snapshot()
        self.reserve()
        self.rpc.receipt.return_value = receipt(slot=115, success=False, deltas={}, lamports_delta=-FEE)
        with patch("live.orders.archive_receipt", side_effect=ValueError("interrupted")), \
             self.assertRaisesRegex(ValueError, "interrupted"):
            await self.j.reconcile(self.rpc, self.book)
        self.book, self.j = Book(self.path, OWNER), Journal(self.folder, OWNER)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "failed")
        after = self.book.snapshot()
        self.assertEqual(after["lamports"], before["lamports"] - FEE)
        self.assertEqual(after["history"], before["history"])
        for field in ("high", "raw", "tier"):
            self.assertEqual(after["positions"][0][field], before["positions"][0][field])
        self.assertIsNone(self.j.pending)
        self.broadcast.assert_not_called()

    async def test_invalid_or_misplaced_profit_price_never_reconciles(self):
        self.reserve()
        self.assertNotIn("verified_exit_usd", self.j.pending)
        self.j.pending["verified_exit_usd"] = 1.55
        self.j._write(self.j.data)
        with self.assertRaisesRegex(Blocked, "profit-sale reference"):
            await self.j.reconcile(self.rpc, self.book)
        self.rpc.receipt.assert_not_awaited()
        self.assertEqual(self.j.pending["signature"], SIG)

    async def test_second_profit_sale_only_accepts_a_valid_original_price(self):
        self.profit_sale()
        self.order = replace(self.order, action=TP2)
        self.checked = replace(self.checked, order=self.order)
        for bad in (True, None, "1.55", float("nan"), 0, -1):
            self.checked = replace(self.checked, reference_usd=bad)
            with self.subTest(mark=bad), self.assertRaisesRegex(Blocked, "profit-sale price"):
                self.reserve()
        self.assertIsNone(self.j.pending)
        self.checked = replace(self.checked, reference_usd=1.70)
        self.reserve()
        self.assertEqual(self.j.pending["verified_exit_usd"], 1.70)
        self.j.pending["verified_exit_usd"] = False
        self.j._write(self.j.data)
        with self.assertRaisesRegex(Blocked, "profit-sale reference"):
            await self.j.reconcile(self.rpc, self.book)
        self.rpc.receipt.assert_not_awaited()

    async def test_profit_reserve_rechecked_at_signing_and_after_reservation(self):
        self.profit_sale()
        rent = RENT
        self.checked = replace(self.checked, prepared=replace(self.checked.prepared, rent=rent))
        self.assertTrue(self.book.exit_still_valid(
            dict(mint=MINT, action=TP1, raw=TRADE // 2), self.checked.reference_usd,
            self.checked.minimum, FEE + rent, self.order.observed_at + .1))
        original = self.book.snapshot
        for stage in ("sign", "broadcast"):
            available = 1_000_000 + 2 * 50_000 + FEE + rent
            def debit(_):
                nonlocal available
                if stage == "sign" or self.j.pending:
                    available -= 1
                return self.ages
            self.recheck.side_effect = debit
            with patch.object(self.book, "snapshot", side_effect=lambda: {**original(), "lamports": available}), \
                 self.subTest(stage=stage), self.assertRaisesRegex(Blocked, "reserved exit fees"):
                await self.send()
            if stage == "sign":
                self.tx.assert_not_called()
                self.assertIsNone(self.j.pending)
            else:
                self.tx.assert_called_once()
                self.assertEqual(self.j.pending["signature"], SIG)
        self.broadcast.assert_not_called()

    async def test_stop_reservation_can_settle_after_reboot_without_restoring_authority(self):
        self.halted_sale()
        until = self.book.snapshot()["halt_until"]
        with self.assertRaisesRegex(Blocked, "drawdown"):
            await self.send()
        self.tx.assert_not_called()
        self.book.protective_stops = True
        self.assertEqual(await self.send(), SIG)
        self.assertTrue(self.j.pending["halted_stop"])
        self.book, self.j = Book(self.path, OWNER), Journal(self.folder, OWNER)
        self.assertFalse(self.book.protective_stops)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "clear")
        view = self.book.snapshot()
        self.assertEqual(view["halt_until"], until)
        self.assertTrue(view["history"][-1]["halted_stop"])
        self.assertEqual(view["positions"], [])
        self.assertFalse(self.book.protective_stops)
        self.broadcast.assert_awaited_once()

    async def test_revocation_after_stop_reservation_prevents_submission(self):
        self.halted_sale()
        self.book.protective_stops = True
        def revoke(_):
            if self.j.pending:
                self.book.protective_stops = False
            return self.ages
        self.recheck.side_effect = revoke
        with self.assertRaisesRegex(Blocked, "drawdown"):
            await self.send()
        self.assertTrue(self.j.pending["halted_stop"])
        self.broadcast.assert_not_awaited()

    async def test_program_changes_never_authorize_or_settle_a_token_2022_order(self):
        self.checked = replace(self.checked, token_program=TOKEN_2022)
        with self.assertRaises(Blocked):
            await self.send()
        self.tx.assert_not_called()
        self.order = replace(self.order, token_program=TOKEN_2022)
        self.checked = replace(self.checked, order=self.order)
        self.reserve()
        self.assertEqual(self.j.pending["token_program"], TOKEN_2022)
        self.j = Journal(self.folder, OWNER)
        for programs in ({}, {MINT: TOKEN_PROGRAM}, {MINT: "unknown"},
                         {MINT: TOKEN_2022, USDC: TOKEN_2022}):
            self.rpc.receipt.return_value = receipt(programs=programs)
            with self.assertRaises(Blocked):
                await self.j.reconcile(self.rpc, self.book)
            self.assertEqual(self.j.pending["signature"], SIG)
        self.rpc.receipt.return_value = receipt(programs={MINT: TOKEN_2022, USDC: TOKEN_PROGRAM})
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(self.book.snapshot()["positions"][0]["program"], TOKEN_2022)

    async def test_quarantine_cannot_turn_a_blocked_token_into_an_empty_balance(self):
        self.b["quarantined"] = {"candidate-ata": MINT}
        with self.assertRaisesRegex(Blocked, "quarantined"):
            await self.send()
        self.tx.assert_not_called()
        self.broadcast.assert_not_awaited()

    async def test_legacy_journal_reconciliation_uses_original_program_only(self):
        self.reserve()
        old = self.j.pending
        old.pop("token_program")
        old.pop("halted_stop")
        old["intent"].pop("token_program")
        self.j._write(self.j.data)
        self.j = Journal(self.folder, OWNER)
        self.rpc.receipt.return_value = receipt(programs={MINT: TOKEN_2022})
        with self.assertRaises(Blocked):
            await self.j.reconcile(self.rpc, self.book)
        self.rpc.receipt.return_value = receipt()
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(self.book.snapshot()["positions"][0]["program"], TOKEN_PROGRAM)

    async def test_interrupted_archive_replay_cannot_double_charge_the_failed_fee(self):
        self.reserve()
        self.rpc.receipt.return_value = receipt(success=False, deltas={}, lamports_delta=-FEE)
        with patch("live.orders.archive_receipt", side_effect=ValueError("test outage")):
            with self.assertRaisesRegex(ValueError, "test outage"):
                await self.j.reconcile(self.rpc, self.book)
        self.book, self.j = Book(self.path, OWNER), Journal(self.folder, OWNER)
        self.assertEqual(self.j.pending["signature"], SIG)
        self.rpc.receipt.return_value.update(blockTime=int(self.now))
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "failed")
        self.assertEqual(self.book.snapshot()["lamports"], self.b["lamports"] - FEE)
        self.assertEqual(self.book.snapshot()["history"], [])
        self.broadcast.assert_not_awaited()

    async def test_unexpected_failed_transaction_identity_keeps_pending(self):
        self.reserve()
        for change in (dict(owner="other"), dict(signature="other"), dict(deltas={MINT: True}),
                       dict(fee=float(FEE)), dict(programs={MINT: TOKEN_2022})):
            self.rpc.receipt.return_value = receipt(success=False, deltas={}, lamports_delta=-FEE) | change
            with self.assertRaises(Blocked):
                await self.j.reconcile(self.rpc, self.book)
            self.assertIsNotNone(self.j.pending)
            self.assertEqual(self.book.snapshot()["lamports"], self.b["lamports"])

    async def test_exit_requires_exact_units_and_minimum_usdc_proceeds(self):
        self.reserve()
        self.rpc.receipt.return_value = receipt()
        await self.j.reconcile(self.rpc, self.book)
        post = {"lamports": self.b["lamports"] - RENT - FEE, "usdc": self.b["usdc"] - TRADE,
                "slot": 113, "tokens": {MINT: {"raw": TRADE, "decimals": 6}}}
        now = time.time()
        self.book.observe(post, {MINT: 0.8}, now, sol_price=SOL_USD)
        self.assertEqual(self.book.exits(now)[0]["action"], "HARD_STOP")
        sell = Intent(MINT, "TEST", "HARD_STOP", TRADE, .8, 6, observed_at=now)
        checked = replace(self.checked, prepared=prepared(rent=0, slot=114),
                          minimum=SALE_FLOOR, order=sell, reverse_minimum=None)
        self.j.reserve(sell, checked, "fake-exit", post)
        for cash, units in ((SALE_FLOOR - 1, TRADE), (SALE, TRADE + 1)):
            self.rpc.receipt.return_value = receipt(slot=115, deltas={USDC: cash, MINT: -units},
                                                    lamports_delta=-FEE)
            with self.assertRaises(Blocked):
                await self.j.reconcile(self.rpc, self.book)
        self.rpc.receipt.return_value = receipt(slot=115, deltas={USDC: SALE, MINT: -TRADE},
                                                lamports_delta=-FEE)
        self.assertEqual(await self.j.reconcile(self.rpc, self.book), "finalized")
        self.assertEqual(self.book.held(), [])
        self.assertEqual(len(self.book.snapshot()["history"]), 2)

    async def test_expiry_requires_elapsed_time_finality_no_status_and_unchanged_balances(self):
        self.reserve()
        start = self.j.pending["at"]
        with self.assertRaises(Blocked):
            await self.j.resolve_expired(self.rpc)
        self.rpc.call.assert_not_awaited()
        empty = {"value": [None], "context": {"slot": 400}}
        valid = {**self.b, "slot": 400}
        bank = {"blockHeight": 233, "absoluteSlot": 400}
        with patch("live.orders.time", new=SimpleNamespace(time=lambda: start + 181)):
            for bad in (233, {}, None, {**bank, "blockHeight": True}, {**bank, "absoluteSlot": 400.},
                        {**bank, "absoluteSlot": 2**64}, {**bank, "blockHeight": 401}):
                self.rpc.call.side_effect = [bad]
                with self.subTest(bank=bad), self.assertRaises(Blocked):
                    await self.j.resolve_expired(self.rpc)
                self.assertIsNotNone(self.j.pending)
            self.rpc.receipt.assert_not_awaited()
            self.rpc.balances.assert_not_awaited()
            for malformed in (None, {"context": {}, "value": [None]}, {**empty, "value": []},
                              {**empty, "value": [None, None]}, {**empty, "value": False},
                              {**empty, "context": {"slot": True}}, {**empty, "context": {"slot": 2**64}}):
                self.rpc.call.side_effect = [bank, malformed]
                with self.subTest(status=malformed), self.assertRaises(Blocked):
                    await self.j.resolve_expired(self.rpc)
                self.assertEqual(self.j.pending["signature"], SIG)
            self.rpc.receipt.assert_not_awaited()
            self.rpc.balances.assert_not_awaited()
            for height, status, record, balance in (
                (232, empty, None, valid),
                (233, {**empty, "value": [{"slot": 113}]}, None, valid),
                (233, {**empty, "context": {"slot": SLOT}}, None, valid),
                (233, {**empty, "context": {"slot": 399}}, None, valid),
                (233, {**empty, "context": {"slot": 400.}}, None, valid),
                (233, {**empty, "context": {}}, None, valid),
                (233, empty, receipt(), valid),
                (233, empty, None, {**valid, "slot": SLOT}),
                (233, empty, None, {**valid, "slot": 399}),
                (233, empty, None, {**valid, "usdc": 1}),
                (233, empty, None, {**valid, "lamports": 1}),
                (233, empty, None, {**valid, "quarantined": {"address": MINT}}),
                (233, empty, None, {**valid, "tokens": {MINT: {"raw": 1}}}),
            ):
                self.rpc.call.side_effect = [{**bank, "blockHeight": height}, status]
                self.rpc.receipt.return_value = record
                self.rpc.balances.return_value = balance
                with self.subTest(height=height, status=status), self.assertRaises(Blocked):
                    await self.j.resolve_expired(self.rpc)
                self.assertIsNotNone(self.j.pending)
            self.rpc.call.side_effect = [bank, empty]
            self.rpc.balances.return_value = valid
            self.assertEqual(await self.j.resolve_expired(self.rpc), "expired")
            self.rpc.balances.assert_awaited_with(OWNER, min_slot=400)
            self.assertEqual(self.rpc.call.await_args_list[-2].args, (
                "getEpochInfo", [{"commitment": "finalized", "minContextSlot": SLOT}]))
        self.assertIsNone(self.j.pending)
        with self.assertRaises(Blocked):
            self.j.available(self.order)
        self.broadcast.assert_not_awaited()

    async def test_expiry_proof_cannot_advance_more_blocks_than_slots(self):
        self.checked = replace(self.checked, prepared=prepared(slot=1000, last_height=900))
        self.reserve()
        floor = 1045
        empty = {"value": [None], "context": {"slot": floor}}
        self.rpc.balances.return_value = {**self.b, "slot": floor}
        with patch("live.orders.time", new=SimpleNamespace(time=lambda: self.j.pending["at"] + 181)):
            for height, slot in ((933, 1044), (934, 1045)):
                self.rpc.call.side_effect = [{"blockHeight": height, "absoluteSlot": slot}]
                with self.assertRaisesRegex(Blocked, "expiry"):
                    await self.j.resolve_expired(self.rpc)
                self.assertIsNotNone(self.j.pending)
            self.rpc.call.side_effect = [{"blockHeight": 933, "absoluteSlot": floor}, empty]
            self.assertEqual(await self.j.resolve_expired(self.rpc), "expired")
        self.broadcast.assert_not_awaited()


class MockTransportTests(unittest.IsolatedAsyncioTestCase):
    async def transport(self, handler):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False) as client:
            await _broadcast(SimpleNamespace(client=client, _url="https://offline.invalid/"),
                             PAYLOAD, SIG, SLOT)

    async def test_only_accepts_matching_transport_acknowledgment_without_retry(self):
        def process(request):
            body = json.loads(request.content)
            self.assertEqual(request.method, "POST")
            self.assertEqual(body["method"], "sendTransaction")
            self.assertEqual(body["params"][0], base64.b64encode(PAYLOAD).decode())
            self.assertEqual(body["params"][1], {"encoding": "base64", "skipPreflight": False,
                             "maxRetries": 0, "preflightCommitment": "confirmed", "minContextSlot": SLOT})
            return httpx.Response(200, json={"result": SIG, "id": body["id"], "jsonrpc": "2.0"})
        mock = Mock(side_effect=process)
        await self.transport(mock)
        mock.assert_called_once()

    async def test_transport_errors_never_leak_response_body_or_retry(self):
        for failure in ("timeout", "redirect", "garbage", "oversize", "id", "signature", "error"):
            def process(request):
                if failure == "timeout":
                    raise httpx.ReadTimeout("redacted-test")
                if failure == "redirect":
                    return httpx.Response(302, headers={"Location": "https://elsewhere.invalid/"})
                if failure == "garbage":
                    return httpx.Response(200, content=b"redacted-test")
                if failure == "oversize":
                    return httpx.Response(200, content=b"x" * 16385)
                data = {"result": SIG, "id": json.loads(request.content)["id"], "jsonrpc": "2.0"}
                data[{"id": "id", "signature": "result", "error": "error"}[failure]] = "redacted-test"
                return httpx.Response(200, json=data)
            call = Mock(side_effect=process)
            with self.subTest(failure=failure), self.assertRaises(Blocked) as err:
                await self.transport(call)
            self.assertNotIn("redacted-test", str(err.exception))
            call.assert_called_once()
