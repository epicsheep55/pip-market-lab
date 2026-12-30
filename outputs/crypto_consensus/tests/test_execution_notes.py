"""Only synthetic journal records and in-memory HTTP requests. No wallet or sockets."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core.storage import append, encode, write
from dashboard import execution_notes as notes
from dashboard.server import handler, snapshot
from live.provider_notice import exit_refusal, refusal
from tests import test_server


NOW = 1_798_901_199
LEGACY = "Entry quote changed pools or predates the ballot evidence"
POOL = "Entry quote did not match the approved pool."
STALE = "Entry quote was older than the price used for the vote."
IMPACT = "Buy route blocked. Estimated impact above 1%."
NORMAL = "Market strategy enabled. Monitoring positions and 12 votes."
CLOSE = "Session closed. Scanner identity changed during this session. No further swaps will be submitted."


class ExecutionNotes(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.state / "execution.jsonl"
        self.clock = self.enterContext(patch("dashboard.server.time.time", return_value=NOW))

    def record(self, message, **changes):
        append(self.log, dict(at=NOW - 30, armed=False, pending=False, message=message) | changes)

    def publish(self, wallet=None, **changes):
        view = dict(pending=False, authorized=False, armed=False, connected=False, history=[])
        write(self.state / "status.json", dict(mode="live", paper=False, portfolio=view | (wallet or {})) | changes)

    def notice(self):
        return snapshot(self.state)["status"].get("execution_note")

    def test_combined_and_separate_checks_never_collapse(self):
        self.publish()
        for text, expected in ((LEGACY,"pool_or_age"), (POOL,"pool"), (STALE,"stale")):
            self.record(text)
            n = self.notice()
            self.assertEqual(set(n), {"at", "category", "title", "detail"})
            self.assertEqual(n["category"], expected)
            if expected == "pool_or_age":
                self.assertIn(" or ", n["detail"])
            elif expected == "pool":
                self.assertNotIn("older", n["detail"])
            else:
                self.assertNotIn("pool", n["detail"])

    def test_no_live_authority_or_vote_identity_in_historical_note(self):
        self.publish(execution_note={"title": "untrusted"})
        self.assertIsNone(self.notice())
        self.record(IMPACT, at=NOW-42.5, symbol="SAMPLE", mint="X"*44, wallet="Y"*44,
                    cycle=117, run_id="untrusted", amount=93.15, other="secret")
        self.record(NORMAL, at=NOW-39, armed=True)
        self.record(CLOSE, at=NOW-10)
        row = self.notice()
        self.assertEqual(row["at"], NOW-42.5)
        self.assertEqual(row["category"], "impact")
        self.assertIn("1%", row["title"])
        for private in ("SAMPLE", "X"*44, "Y"*44, "untrusted", "93.15", "secret", "cycle", IMPACT):
            self.assertNotIn(private, encode(row))
        self.assertFalse(snapshot(self.state)["status"]["portfolio"]["authorized"])

    def test_private_session_entry_checks_are_allowlisted_without_wallet_or_error_payloads(self):
        from live.session import (_PREPARATION_NOTICES, _RPC_NOTICES, _pause_notice,
                                  PreflightError, RpcError, httpx)
        self.publish()
        errors = [*(RpcError(k) for k in _RPC_NOTICES), *(PreflightError(k) for k in _PREPARATION_NOTICES),
                  RpcError("private endpoint"), PreflightError("private failure"), TimeoutError("private"),
                  httpx.ConnectError("private host"), ValueError("private")]
        for exc in errors:
            text = _pause_notice(exc, "entry", pending=False)
            self.record(text)
            notice = self.notice()
            self.assertIsNotNone(notice, text)
            self.assertNotIn("private", encode(notice))
            self.assertNotIn("Buy skipped.", encode(notice))
            self.record(text + " private")
            self.assertIsNone(self.notice())
        for stage, pending in (("entry", True), ("submit", False), ("refresh", False), ("exit", False)):
            self.record(_pause_notice(TimeoutError(), stage, pending=pending))
            self.assertIsNone(self.notice())
        self.record("Account cost exceeded the verified estimate")
        self.assertEqual(self.notice()["category"], "cost")

    def test_distinguishes_sale_from_a_resale_test_and_cost_from_price(self):
        self.publish()
        for message, category, hint in (
            (IMPACT, "impact", "Buy"),
            ("Sell route blocked. Estimated impact above 1%.", "impact", "Sale"),
            ("Buy blocked. Exit quote failed. Estimated impact above 1%.", "impact", "Resale"),
            ("Buy quote outside the 3% limit for the market quote.", "price", "Buy"),
            ("Buy blocked. Exit quote outside the 3% limit for the market quote.", "price", "Resale"),
            ("Sell quote outside the 3% limit for the market quote.", "price", "Sale"),
            ("Buy blocked. The exit quote expired.", "stale", "Resale"),
            ("Buy route blocked. Unsupported split Token-2022 route.", "route", "Buy"),
            ("Buy blocked. Exit quote failed. Invalid price impact estimate.", "data", "Resale"),
            ("Immediate return route unavailable or too expensive", "route", "Resale"),
            ("Missing independent price or depth", "data", "Market"),
            ("Rent and fees could immediately trigger the 15% hard stop", "cost", "Setup"),
            ("Return route would recover less than 95% after network fees", "cost", "Round trip"),
        ):
            with self.subTest(message=message):
                self.record(message)
                self.assertEqual(self.notice()["category"], category)
                self.assertIn(hint, self.notice()["title"])

    def test_fixed_provider_notices_only(self):
        self.publish()
        for name in ("Kraken", "Jupiter"):
            for code in (400, 401, 403, 404, 408, 422, 429, 451, 500, 502, 503, 504, 599):
                msg = refusal(name, code)
                self.record(msg)
                n = self.notice()
                self.assertEqual(n["category"], "provider")
                self.assertIn(name, n["title"])
                self.assertEqual("limited requests" in n["title"], code==429)
                if name == "Jupiter":
                    self.record("Buy blocked. " + exit_refusal(msg))
                    self.assertIn("resale", self.notice()["detail"])
        for text in ("", IMPACT+" ", " "+POOL, POOL+"\nprivate payload",
                     refusal("Jupiter",429)+" private payload", "<b>"+STALE+"</b>"):
            self.record(text)
            self.assertIsNone(self.notice())

    def test_no_note_with_wrong_mode_pending_or_later_fill(self):
        self.record(POOL)
        for changes in (dict(paper=True), dict(mode="mock"), dict(paper=0), dict(portfolio=None)):
            self.publish(**changes)
            self.assertIsNone(self.notice())
        for wallet in (dict(pending=True), dict(pending=0), dict(risk_unverified=True),
                       dict(history=[dict(at=NOW-29, action="BUY")])):
            self.publish(wallet)
            self.assertIsNone(self.notice())
        self.publish(dict(history=[dict(at=NOW-31, action="BUY")]))
        self.assertEqual(self.notice()["category"], "pool")

    def test_clear_on_submission_pending_or_confirmation_and_no_cache(self):
        self.publish()
        request = test_server.ObservationHandlerTests()
        request.reader = handler(self.state)
        def get():
            code, headers, data = request.call("/api/status")
            self.assertEqual(code, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            return json.loads(data)["status"].get("execution_note")
        for marker in ("Submitted. New orders paused until final confirmation.",
                       "Finalized swap recorded. Refreshing balances.",
                       "Submission unconfirmed. Checking the original signature.",
                       "Waiting for the finalized receipt. Further orders are locked.",
                       "Receipt checked. Automatic swaps are off."):
            self.record(IMPACT)
            self.assertEqual(get()["category"], "impact")
            self.record(marker, at=NOW-20)
            self.record(NORMAL, at=NOW-10, armed=True)
            self.assertIsNone(get())
        self.record(STALE, at=NOW-1)
        self.assertIsNotNone(get())
        self.log.unlink()
        self.assertIsNone(get())
        self.assertEqual(request.call("/execution.jsonl")[0],404)

    def test_omit_future_expired_missing_malformed_or_ambiguous_rows(self):
        row = dict(at=NOW-1, message=IMPACT, pending=False, armed=False)
        self.assertIsNone(notes.last_block(self.state, NOW))
        for change in (dict(at=True), dict(at=str(NOW)), dict(at=-1), dict(at=NOW+0.01),
                       dict(at=NOW-86400), dict(at=1e22), dict(armed=True), dict(armed=0),
                       dict(pending=True), dict(pending=None), dict(message=True), dict(message={})):
            self.log.write_bytes((encode(row | change)+"\r\n").encode())
            self.assertIsNone(notes.last_block(self.state,NOW))
        good=(encode(row)+"\r\n").encode()
        for line in (b"null\n", b"{", b"[]\n", b"x"*1200+b"\n", b"\xff\n",
                     good.rstrip(), good.replace(b'"at":',b'"at":0,"at":'),
                     good.replace(b'"at":',b'"at":NaN,"n":')):
            self.log.write_bytes(good+line)
            self.assertIsNone(notes.last_block(self.state,NOW))
        self.log.write_bytes(good)
        self.assertIsNotNone(notes.last_block(self.state,NOW))
        self.assertIsNone(notes.last_block(self.state,NOW+86400))

    def test_one_small_tail_read_no_retry_or_old_segments(self):
        self.publish()
        self.log.write_bytes(b"x"*(3*notes._TAIL)+b"\n")
        self.record(IMPACT)
        self.log.with_suffix(".1.jsonl").write_bytes(b"ignored")
        with patch.object(notes.os, "read", wraps=os.read) as read:
            self.assertEqual(self.notice()["category"], "impact")
            self.assertEqual(read.call_count, 1)
            self.assertEqual(read.call_args.args[1], notes._TAIL)
        with patch.object(notes.os, "read", side_effect=PermissionError("private")) as read:
            self.assertIsNone(self.notice())
            self.assertEqual(read.call_count, 1)
        self.log.unlink()
        self.log.mkdir()
        self.assertIsNone(self.notice())

    def test_no_indirection_or_overlapping_writer(self):
        self.publish()
        self.record(IMPACT)
        original = os.read
        def append_during_read(fd, size):
            data = original(fd, size)
            self.record("Submitted. New orders paused until final confirmation.", at=NOW)
            return data
        with patch.object(notes.os, "read", side_effect=append_during_read):
            self.assertIsNone(self.notice())
        self.record(POOL, at=NOW)
        self.assertIsNotNone(self.notice())
        with patch.object(notes.stat, "S_ISREG", return_value=False), patch.object(notes.os, "open") as opened:
            self.assertIsNone(notes.last_block(self.state, NOW))
            opened.assert_not_called()
