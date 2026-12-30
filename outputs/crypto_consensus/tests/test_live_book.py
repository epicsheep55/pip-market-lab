"""Synthetic raw balances and finalized receipt fixtures. No RPC or signer."""
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from core.limits import BALANCE, FIXED, limits_for
from core.storage import fingerprint
from live.book import Book, COOLDOWN, DAY, FRESH, IncompatibleBudget, MICRO, TP1, TP2, USDC
from live.rpc import TOKEN_2022, TOKEN_PROGRAM

NOW = 1_800_000_000
OWNER = "fixture-owner"
NATIVE = 10_000_000  # Fee reserve valued at $1 at $100/SOL
_OLD_LIMITS = dict(BUDGET=Decimal("500"), FLOOR=Decimal("425"),
                   MIN_ENTRY=Decimal("25"), MAX_ENTRY=Decimal("50"))


def legacy_limits(case):
    """Keep the original large-number regression fixtures confined to tests."""
    case.enterContext(patch.multiple("live.book", **_OLD_LIMITS))
    case.enterContext(patch.multiple("live.session", **_OLD_LIMITS))
    case.enterContext(patch.multiple("live.watch", BUDGET=_OLD_LIMITS["BUDGET"], FLOOR=_OLD_LIMITS["FLOOR"]))


def receipt(cash=-25 * MICRO, units=25 * MICRO, *, mint="A", decimals=6, slot=10,
            fee=0, native=None):
    return {"success": True, "slot": slot, "fee": fee,
            "lamports_delta": -fee if native is None else native,
            "deltas": {USDC: cash, mint: units}, "decimals": {USDC: 6, mint: decimals}}


def balances(cash=499 * MICRO, native=NATIVE, *, slot=10, **positions):
    return {"usdc": cash, "lamports": native, "slot": slot,
            "tokens": {m: {"raw": q, "decimals": 6, "account": "fixture"} for m, q in positions.items()}}


class TenDollarBookTests(unittest.TestCase):
    """Exercise installed production limits without any patched constants."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "book.json"
        self.book = Book(self.path, OWNER)

    def mark(self, cash=9 * MICRO, native=NATIVE, *, fx=1.0, now=NOW):
        wallet = balances(cash, native, slot=10 + now - NOW)
        return self.book.observe(wallet, {}, now, sol_price=100, usdc_price=fx)

    def test_total_includes_sol_and_higher_of_nominal_and_marked_cash(self):
        for changes in (dict(cash=9 * MICRO + 1), dict(native=NATIVE + 1), dict(fx=1.005),
                        dict(cash=9 * MICRO + 1, fx=.995), dict(cash=10 * MICRO)):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, r"\$10\.00"):
                self.mark(**changes)
            self.assertFalse(self.path.exists())
        view = self.mark()
        self.assertEqual((view["budget"], view["capital"], view["cash"], view["equity"]), (10, 10, 9, 10))
        self.assertTrue(view["funded"])
        for amount in (.50, .75, 1):
            self.assertTrue(self.book.can_enter("A", amount, NOW))
        for amount in (.499999, .5000001, 1.000001, 10, 25, 500):
            self.assertFalse(self.book.can_enter("A", amount, NOW))

    def test_minimum_funding_reserve_and_ten_percent_limit(self):
        for changes in (dict(cash=7_499_999), dict(cash=7_499_999, fx=1.005),
                        dict(cash=7_500_000, fx=.995), dict(native=NATIVE - 1),
                        dict(cash=499_999, native=81_000_000)):
            with self.subTest(changes=changes):
                self.assertFalse(self.mark(**changes)["funded"])
                self.assertFalse(self.book.can_enter("A", .5, NOW))
        self.assertEqual(self.mark(7_500_000)["capital"], 8.5)
        self.assertTrue(self.book.can_enter("A", .85, NOW))
        self.assertFalse(self.book.can_enter("A", .850001, NOW))

    def test_finalized_rent_and_fee_count_against_one_dollar_cap_and_equity(self):
        self.mark()
        def purchase(raw):
            entry = receipt(-raw, raw, fee=5000, native=-2_044_280)
            self.book.apply("swap", "A", "A", "BUY", entry, NOW)
        with self.assertRaisesRegex(ValueError, "Unexpected entry"):
            purchase(795_573)
        self.assertEqual(self.book.snapshot()["history"], [])
        purchase(795_572)
        view = Book(self.path, OWNER).snapshot()
        self.assertEqual(view["positions"][0]["cost"], 1)
        self.assertEqual(view["lamports"], NATIVE - 2_044_280)
        self.assertEqual(view["equity"], 9.795572)
        self.assertEqual(view["trading_pnl"], -.204428)

    def test_usdc_premium_and_percentage_cap_are_checked_at_settlement(self):
        self.mark(7_500_000)
        with self.assertRaisesRegex(ValueError, "Unexpected entry"):
            self.book.apply("large", "A", "A", "BUY", receipt(-850_000, 850_000, fee=1), NOW)
        self.mark(7_500_000, native=NATIVE, now=NOW + 1, fx=1.005)
        self.assertFalse(self.book.can_enter("A", .85, NOW + 1))
        self.assertTrue(self.book.can_enter("A", .849, NOW + 1))

    def test_below_par_usdc_must_cover_fifty_cents_before_fees(self):
        self.mark(fx=.995)
        self.assertFalse(self.book.can_enter("A", .502512, NOW))
        self.assertTrue(self.book.can_enter("A", .502513, NOW))
        with self.assertRaisesRegex(ValueError, "Unexpected entry"):
            self.book.apply("small", "A", "A", "BUY", receipt(-502_512, 502_512, fee=5000), NOW)
        self.book.apply("valid", "A", "A", "BUY", receipt(-502_513, 502_513, fee=5000), NOW)
        self.assertEqual(self.book.snapshot()["positions"][0]["cost"], .500500435)

    def test_failed_swap_fee_alone_can_freeze_the_account_once(self):
        self.mark(7_500_000)
        failure = dict(slot=11, success=False, fee=5000, lamports_delta=-5000, deltas={})
        self.assertTrue(self.book.apply_failed_fee("failed", failure, NOW + 1))
        self.book = Book(self.path, OWNER)
        self.assertFalse(self.book.apply_failed_fee("failed", failure, NOW + 2))
        view = self.book.snapshot()
        self.assertEqual(view["equity"], 8.4995)
        self.assertEqual(view["realized"], -.0005)
        self.assertEqual(view["halt_until"], NOW + DAY + 1)
        self.assertEqual(view["positions"], [])

    def test_withdrawal_triggers_persistent_halt_without_reporting_trading_loss(self):
        self.mark()
        self.assertEqual(self.mark(7_500_000, now=NOW + 1)["halt_until"], 0)
        view = self.mark(7_499_999, now=NOW + 2)
        self.assertEqual(view["halt_until"], NOW + DAY + 2)
        self.assertEqual(view["trading_pnl"], 0)
        self.book = Book(self.path, OWNER)
        after = self.mark(499 * MICRO, now=NOW + 3)
        self.assertEqual(after["equity"], 8.499999)
        self.assertEqual(after["halt_until"], view["halt_until"])
        self.assertFalse(self.book.can_enter("A", .5, NOW + 3))

    def test_funded_old_ledger_remains_intact_after_withdrawal_and_rejection(self):
        with patch.multiple("live.book", **_OLD_LIMITS):
            self.mark(499 * MICRO)
            self.assertEqual(self.mark(9 * MICRO, now=NOW + 1)["equity"], 10)
        original = {path: path.read_bytes() for path in self.path.parent.iterdir()}
        with self.assertRaisesRegex(IncompatibleBudget, r"\$10\.00"):
            Book(self.path, OWNER)
        self.assertEqual(original, {path: path.read_bytes() for path in self.path.parent.iterdir()})


class BalanceFundingTests(unittest.TestCase):
    """A no-pause account is a first-funding choice, never a runtime switch."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "book.json"
        self.marker = self.path.with_name("book.json.created")
        self.book = Book(self.path, OWNER)

    def mark(self, cash=7 * MICRO, native=NATIVE, *, mode=None, preview=False, fx=1.0,
             sol=100, now=NOW, prices=None, **holdings):
        wallet = balances(cash, native, slot=10 + now - NOW, **holdings)
        return self.book.observe(wallet, prices or {}, now, sol_price=sol, usdc_price=fx,
                                 funding_mode=mode, preview_initial=preview)

    def state(self):
        return json.loads(self.path.read_text())["state"]

    def save(self, state):
        self.path.write_text(json.dumps({"state": state, "checksum": fingerprint(state)}))

    def test_preview_is_read_only_and_commit_requires_repeating_the_mode(self):
        preview = self.mark(7_130_000, mode=BALANCE, preview=True)
        self.assertTrue(preview["preview"] and preview["funded"])
        self.assertEqual((preview["budget"], preview["capital"], preview["risk_mode"]), (10, 8.13, BALANCE))
        self.assertEqual(Decimal(preview["capital_exact"]), Decimal("8.13"))
        limits = limits_for(preview)
        self.assertEqual((limits.floor, limits.min_entry, limits.max_entry),
                         (0, Decimal("0.41"), Decimal("0.81")))
        self.assertFalse(self.path.exists() or self.marker.exists())
        self.assertFalse(self.book.snapshot()["funded"])
        self.assertFalse(self.book.can_enter("A", .41, NOW))
        self.assertFalse(self.mark(7_130_000, preview=True)["funded"])
        view = self.mark(7_130_000, mode=BALANCE)
        self.assertEqual(limits_for(view), limits)
        self.assertEqual(view["capital_exact"], preview["capital_exact"])
        self.assertEqual(view["halt_until"], 0)
        for amount, allowed in ((.409999, False), (.41, True), (.81, True), (.810001, False)):
            self.assertEqual(self.book.can_enter("A", amount, NOW), allowed)
        self.book = Book(self.path, OWNER)
        self.assertFalse(self.book.can_enter("A", .41, NOW))
        self.assertEqual(limits_for(self.mark(7_130_000, now=NOW + 1)), limits)
        self.assertTrue(self.book.can_enter("A", .41, NOW + 1))

    def test_funding_rejects_invalid_amounts_reserves_modes_and_both_cap_overruns(self):
        cases = (dict(cash=0, native=0), dict(cash=0), dict(cash=-1), dict(cash=True),
                 dict(cash="3000000"), dict(cash=50_000), dict(native=NATIVE - 1), dict(native=True),
                 dict(cash=9 * MICRO, native=NATIVE + 1), dict(cash=9 * MICRO + 1, fx=.995),
                 dict(cash=9 * MICRO, fx=1.005), dict(cash=500 * MICRO), dict(sol=float("nan")),
                 dict(mode=""), dict(mode=True), dict(mode="disabled"), dict(mode={}))
        for changes in cases:
            for preview in (True, False):
                with self.subTest(changes=changes, preview=preview), self.assertRaises(ValueError):
                    self.mark(preview=preview, **({"mode": BALANCE} | changes))
                self.assertFalse(self.path.exists() or self.marker.exists())
        view = self.mark(9 * MICRO, mode=BALANCE)
        self.assertEqual((view["capital"], view["risk_mode"]), (10, BALANCE))

    def test_limits_use_unrounded_marked_capital_not_par_or_later_sol_price(self):
        view = self.mark(7_001_001, fx=.995, mode=BALANCE)
        expected = Decimal("7.001001") * Decimal(".995") + 1
        self.assertEqual(Decimal(view["capital_exact"]), expected)
        self.assertEqual(limits_for(view).min_entry, Decimal(".40"))
        self.assertEqual(limits_for(view).max_entry, Decimal(".79"))
        self.assertFalse(self.book.can_enter("A", .402010, NOW))
        self.assertTrue(self.book.can_enter("A", .402011, NOW))
        after = self.mark(9 * MICRO, native=NATIVE * 2, sol=300, now=NOW + 1)
        self.assertEqual(after["capital_exact"], view["capital_exact"])
        self.assertEqual((after["cash"], after["lamports"]), (7.001001, NATIVE))
        self.assertTrue(self.book.can_enter("A", .79, NOW + 1))
        self.assertFalse(self.book.can_enter("A", .790001, NOW + 1))

    def test_small_valid_net_balance_has_no_fixed_fifty_cent_minimum(self):
        preview = self.mark(2_200_000, sol=20, mode=BALANCE, preview=True)
        self.assertEqual(preview["usdc_raw"], 2_200_000)
        self.assertEqual(preview["capital"], 2.4)
        self.mark(2_200_000, sol=20, mode=BALANCE)
        for amount, allowed in ((.119999, False), (.12, True), (.24, True), (.240001, False)):
            self.assertEqual(self.book.can_enter("A", amount, NOW), allowed)
        self.book.apply("small", "A", "A", "BUY", receipt(-120_000, 120_000, fee=5000), NOW)
        saved = Book(self.path, OWNER).snapshot()
        self.assertEqual(saved["positions"][0]["cost"], .1201)
        self.assertEqual((saved["equity"], saved["halt_until"]), (2.3999, 0))

    def test_withdrawal_lowers_spending_limit_without_resetting_principal_or_triggering_pause(self):
        original = self.mark(mode=BALANCE)
        for step, cash in enumerate((4 * MICRO, 9 * MICRO), 1):
            self.book = Book(self.path, OWNER)
            view = self.mark(cash, now=NOW + step)
            self.assertEqual(view["capital_exact"], original["capital_exact"])
            self.assertEqual((view["equity"], view["trading_pnl"], view["external_debits_usd"]), (5, 0, 3))
            self.assertEqual((view["risk_mode"], view["halt_until"]), (BALANCE, 0))
            self.assertTrue(self.book.can_enter("A", .50, NOW + step))
            self.assertFalse(self.book.can_enter("A", .500001, NOW + step))
            self.assertFalse(self.book.can_enter("A", .399999, NOW + step))

    def test_rent_fees_and_restored_gas_never_expand_either_limit(self):
        self.mark(mode=BALANCE)
        def buy(raw):
            row = receipt(-raw, raw, fee=5000, native=-2_044_280)
            self.book.apply("swap", "A", "A", "BUY", row, NOW)
        with self.assertRaisesRegex(ValueError, "Unexpected entry"):
            buy(595_573)
        buy(595_572)
        self.book = Book(self.path, OWNER)
        view = self.book.snapshot()
        self.assertEqual((view["equity"], view["positions"][0]["cost"]), (7.795572, .8))
        funds = balances(6_404_428, NATIVE, slot=11, A=595_572)
        self.book.observe(funds, {"A": 1}, NOW + 1, sol_price=100)
        adjusted = self.book.reallocate_gas(funds, 100, NOW + 1)
        self.assertEqual((adjusted["cash"], adjusted["capital"], adjusted["halt_until"]), (6.2, 8, 0))
        self.assertEqual(adjusted["equity"], view["equity"])

    def test_sixteen_percent_loss_keeps_individual_stops_without_an_account_pause(self):
        self.mark(mode=BALANCE)
        self.book.apply("a", "A", "A", "BUY", receipt(-800_000, 800_000), NOW)
        self.mark(6_200_000, prices={"A": 1}, A=800_000)
        self.book.apply("b", "B", "B", "BUY", receipt(-800_000, 800_000, mint="B"), NOW)
        view = self.mark(5_400_000, prices={"A": .2, "B": .2}, A=800_000, B=800_000)
        self.assertEqual((view["equity"], view["trading_pnl"], view["halt_until"]), (6.72, -1.28, 0))
        for i, mint in enumerate(("A", "B")):
            stops = self.book.exits(NOW + i)
            self.assertEqual(len(stops), 2 - i)
            request = next(r for r in stops if r["mint"] == mint)
            self.assertEqual((request["action"], request["raw"]), ("HARD_STOP", 800_000))
            self.assertTrue(self.book.exit_still_valid(request, .2, 150_000, 5000, NOW + i + 1))
            row = receipt(160_000, -800_000, mint=mint, slot=11 + i, fee=5000)
            self.book.apply("sell" + mint, mint, mint, "HARD_STOP", row, NOW + i + 1)
            remaining = {} if i else {"B": 800_000}
            view = self.mark(5_560_000 + i * 160_000, NATIVE - (i + 1) * 5000, now=NOW + i + 1,
                             prices={"B": .2}, **remaining)
        self.assertEqual((view["realized"], view["halt_until"]), (-1.281, 0))
        self.assertTrue(self.book.can_enter("C", .6719, NOW + 2))
        self.assertFalse(self.book.can_enter("C", .671901, NOW + 2))
        failure = dict(slot=13, success=False, fee=5000, lamports_delta=-5000, deltas={})
        self.assertTrue(self.book.apply_failed_fee("fee", failure, NOW + 3))
        self.assertFalse(Book(self.path, OWNER).apply_failed_fee("fee", failure, NOW + 4))
        self.assertEqual(self.book.snapshot()["halt_until"], 0)

    def test_existing_fixed_v2_pause_survives_migration_and_profile_switch_attempts(self):
        self.mark(9 * MICRO, mode=FIXED)
        self.mark(now=NOW + 1)
        previous = self.state()
        previous.update(version=2)
        previous.pop("risk_mode")
        self.save(previous)
        old_book, old_marker = self.path.read_bytes(), self.marker.read_bytes()
        self.book = Book(self.path, OWNER)
        self.assertEqual(self.book.snapshot()["halt_until"], NOW + DAY + 1)
        for mode in (BALANCE, FIXED):
            for preview in (True, False):
                with self.subTest(mode=mode, preview=preview), self.assertRaises(ValueError):
                    self.mark(mode=mode, preview=preview, now=NOW + 2)
                self.assertEqual(self.path.read_bytes(), old_book)
                self.assertEqual(self.marker.read_bytes(), old_marker)
        current = self.mark(9 * MICRO, now=NOW + 2)
        self.assertEqual((current["risk_mode"], current["halt_until"]), (FIXED, NOW + DAY + 1))
        self.assertFalse(self.book.can_enter("A", .50, NOW + 2))
        self.assertEqual((self.state()["version"], self.marker.read_bytes()), (3, old_marker))
        self.save(previous | {"capital": "500"})
        with self.assertRaises(IncompatibleBudget):
            Book(self.path, OWNER)

    def test_exact_legacy_schema_only_and_no_implied_opt_out(self):
        self.mark(9 * MICRO)
        v2 = self.state()
        v2.pop("risk_mode")
        v2.update(version=2)
        for version in (1, 2):
            original = v2 | {"version": version}
            if version == 1:
                for key in ("external_debits_usd", "external_usdc_raw", "external_lamports", "last_external_debit"):
                    original.pop(key)
            self.save(original)
            self.assertEqual(Book(self.path, OWNER).snapshot()["risk_mode"], FIXED)
            for bad in (original | {"risk_mode": BALANCE}, original | {"version": True},
                        original | {"extra": 1}, {k: v for k, v in original.items() if k != "history"}):
                self.save(bad)
                with self.subTest(version=version, keys=bad.keys()), self.assertRaises(ValueError):
                    Book(self.path, OWNER)
        # Editing a fixed profile alone cannot replace the required balance marker.
        self.save(v2 | {"version": 3, "risk_mode": BALANCE})
        with self.assertRaises(ValueError):
            Book(self.path, OWNER)

    def test_never_funded_legacy_book_accepts_one_reviewed_balance_commit(self):
        self.assertFalse(self.mark()["funded"])
        previous = self.state()
        previous.update(version=2)
        previous.pop("risk_mode")
        self.save(previous)
        old_book, old_marker = self.path.read_bytes(), self.marker.read_bytes()
        self.book = Book(self.path, OWNER)
        preview = self.mark(mode=BALANCE, preview=True)
        self.assertTrue(preview["funded"])
        self.assertEqual((self.path.read_bytes(), self.marker.read_bytes()), (old_book, old_marker))
        self.mark(mode=BALANCE)
        self.assertNotEqual(old_marker, self.marker.read_bytes())
        self.book = Book(self.path, OWNER)
        self.assertEqual(self.book.snapshot()["risk_mode"], BALANCE)
        current = self.path.read_bytes()
        for mode in (FIXED, BALANCE):
            with self.assertRaises(ValueError):
                self.mark(9 * MICRO, mode=mode)
            self.assertEqual(self.path.read_bytes(), current)
        with self.assertRaises(ValueError):
            Book(self.path, "different-owner")
        with self.assertRaises(ValueError):
            self.book.observe(balances(7 * MICRO) | {"owner": "other-owner"}, {}, NOW, sol_price=100)

    def test_malformed_never_funded_or_foreign_file_cannot_begin_a_new_profile(self):
        self.assertFalse(self.mark()["funded"])
        original = self.state()
        for change in (dict(risk_mode=BALANCE), dict(capital="8.00"), dict(owner="another"),
                       dict(halt_until=NOW + DAY), dict(receipts={"old": "receipt"}),
                       dict(history=[{"action": "BUY"}]), dict(gas_allowance=NATIVE)):
            self.save(original | change)
            before = self.path.read_bytes()
            with self.subTest(change=change), self.assertRaises(ValueError):
                Book(self.path, OWNER)
            self.assertEqual(before, self.path.read_bytes())

    def test_marker_binds_mode_and_exact_first_principal_across_restarts(self):
        self.mark(9 * MICRO, mode=BALANCE)
        original = self.state()
        marker = self.marker.read_bytes()
        for invalid in (dict(risk_mode=FIXED), dict(risk_mode=""), dict(risk_mode=True),
                        dict(halt_until=NOW + DAY), dict(funded=False), dict(capital="9.99"),
                        dict(capital="0"), dict(capital="-1"), dict(capital="NaN"), dict(capital=10),
                        dict(capital="10.01"), dict(capital="1e0"), dict(capital=" 8 ")):
            self.save(original | invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Book(self.path, OWNER)
            self.assertEqual(self.marker.read_bytes(), marker)
        self.save(original)
        for edits in (dict(capital="9.99"), dict(risk_mode=FIXED), dict(owner="another-owner")):
            self.marker.write_text(json.dumps(json.loads(marker) | edits))
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                Book(self.path, OWNER)
        self.marker.write_bytes(marker)
        self.assertEqual(Book(self.path, OWNER).snapshot()["risk_mode"], BALANCE)

    def test_commit_cannot_replace_first_capital_or_mode(self):
        self.mark(9 * MICRO, mode=BALANCE)
        original = self.path.read_bytes(), self.marker.read_bytes()
        for edits in (dict(capital="9.50"), dict(risk_mode=FIXED), dict(funded=False)):
            with self.subTest(edits=edits), self.assertRaisesRegex(ValueError, "cannot be changed"):
                self.book._commit(self.state() | edits, NOW + 1)
            self.assertEqual((self.path.read_bytes(), self.marker.read_bytes()), original)

    def test_interrupted_first_balance_commit_cannot_fall_back_to_an_unfunded_file(self):
        self.assertFalse(self.mark()["funded"])
        old_book, old_marker = self.path.read_bytes(), self.marker.read_bytes()
        from core.storage import write
        def interrupt(path, data):
            if path == self.path:
                raise OSError("Synthetic interrupted write")
            write(path, data)
        with patch("live.book.write", side_effect=interrupt), self.assertRaises(OSError):
            self.mark(mode=BALANCE)
        self.assertEqual(self.path.read_bytes(), old_book)
        self.assertNotEqual(self.marker.read_bytes(), old_marker)
        with self.assertRaises(ValueError):
            Book(self.path, OWNER)
        with self.assertRaises(ValueError):
            self.mark(9 * MICRO)


class RealFillBookTests(unittest.TestCase):
    def setUp(self):
        legacy_limits(self)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "book.json"
        self.b = Book(self.path, OWNER)

    def mark(self, prices=None, now=NOW, sol=100, fx=1.0, **kwargs):
        kwargs.setdefault("slot", 10 + int(max(0, now - NOW)))
        return self.b.observe(balances(**kwargs), prices or {}, now, sol_price=sol, usdc_price=fx)

    def buy(self, mint="A", **kwargs):
        return self.b.apply("buy_" + mint, mint, mint, "BUY", receipt(mint=mint, **kwargs), NOW)

    def test_no_default_equity_or_simulated_fill(self):
        self.assertFalse(self.path.exists())
        self.assertEqual(self.b.snapshot()["equity"], 0)
        self.assertFalse(self.b.can_enter("A", 25, NOW))
        for kwargs in ({"cash": 0, "native": 0}, {"cash": 499 * MICRO, "native": 0},
                       {"cash": 423 * MICRO}, {"cash": 24 * MICRO, "native": 4_010_000_000}):
            view = self.mark(**kwargs)
            self.assertFalse(view["funded"])
            self.assertEqual(view["halt_until"], 0)
            self.assertFalse(self.b.can_enter("A", 25, NOW))
        view = self.mark(cash=424 * MICRO)
        self.assertEqual(view["capital"], 425)
        self.assertTrue(view["funded"])
        self.assertTrue(self.b.can_enter("A", 42.50, NOW))
        self.assertFalse(self.b.can_enter("A", 42.500001, NOW))
        self.assertEqual(self.b.snapshot()["history"], [])

    def test_no_excess_capital_even_one_microdollar(self):
        with self.assertRaises(ValueError):
            self.mark(cash=499 * MICRO + 1)
        self.assertFalse(self.path.exists())
        view = self.mark()
        self.assertEqual((view["cash"], view["equity"], view["capital"]), (499, 500, 500))
        self.assertTrue(self.b.can_enter("A", 50, NOW))
        for amount in (24.999999, 50.000001, 25.0000001, 500, float("nan"), True, "25"):
            self.assertFalse(self.b.can_enter("A", amount, NOW), amount)
        self.assertFalse(self.b.can_enter(USDC, 25, NOW))
        self.assertFalse(self.b.can_enter("A", 25, NOW + FRESH + 1))
        self.assertFalse(self.b.can_enter("A", 25, NOW - 1))

    def test_initial_funding_checks_marked_and_nominal_caps_and_rejects_unreliable_fx(self):
        for fx in (None, False, float("nan"), "1", .994999, 1.005001):
            with self.assertRaises(ValueError):
                self.mark(fx=fx)
        with self.assertRaises(ValueError):
            self.mark(cash=499 * MICRO + 1, fx=.995)
        with self.assertRaises(ValueError):
            self.mark(fx=1.005)
        self.assertFalse(self.path.exists())
        view = self.mark(cash=425 * MICRO, fx=.995)
        self.assertFalse(view["funded"])
        self.assertEqual(view["equity"], 423.875)

    def test_settlement_rate_alone_can_trigger_persistent_drawdown(self):
        wallet = {"cash": 425 * MICRO, "native": NATIVE}
        self.assertEqual(self.mark(**wallet)["equity"], 426)
        view = self.mark(**wallet, fx=.995, now=NOW + 1)
        self.assertEqual(view["cash"], 425)
        self.assertEqual(view["cash_usd"], 422.875)
        self.assertEqual(view["equity"], 423.875)
        self.assertEqual(view["unrealized"], -2.125)
        self.assertEqual(view["halt_until"], NOW + 1 + DAY)
        self.b = Book(self.path, OWNER)
        self.assertEqual(self.b.snapshot()["usdc_price"], .995)
        self.mark(**wallet, now=NOW + 2)
        self.assertFalse(self.b.can_enter("A", 25, NOW + 2))

    def test_usdc_ticket_conversion_and_realized_cost_basis_at_both_rates(self):
        self.mark(cash=450 * MICRO, fx=1.005)
        self.assertTrue(self.b.can_enter("A", 45.09, NOW))
        self.assertFalse(self.b.can_enter("A", 45.10, NOW))
        self.mark(cash=450 * MICRO, fx=.995)
        self.assertFalse(self.b.can_enter("A", 25.125628, NOW))
        self.assertTrue(self.b.can_enter("A", 25.125629, NOW))
        with self.assertRaises(ValueError):
            self.buy(cash=-25 * MICRO)
        self.buy(cash=-30 * MICRO, units=30 * MICRO)
        view = self.b.snapshot()
        self.assertEqual(view["cash"], 420)
        self.assertEqual(view["history"][0]["amount"], 29.85)
        self.assertEqual(view["history"][0]["usdc_raw"], 30_000_000)
        self.assertEqual(view["positions"][0]["entry"], .995)
        self.assertEqual(view["positions"][0]["cost"], 29.85)
        self.mark({"A": .80}, cash=420 * MICRO, A=30 * MICRO, fx=1.005)
        self.b.apply("exit", "A", "A", "HARD_STOP", receipt(24 * MICRO, -30 * MICRO), NOW)
        self.assertEqual(self.b.snapshot()["realized"], -5.73)
        self.assertEqual(self.b.snapshot()["equity"], 447.22)

    def test_fee_also_counts_against_entry_ceiling(self):
        self.mark()
        with self.assertRaises(ValueError):
            self.buy(cash=-50 * MICRO, fee=5000)
        self.buy(cash=-49_999_500, fee=5000)
        self.assertEqual(self.b.snapshot()["positions"][0]["cost"], 50)

    def test_no_credit_for_airdrops_or_external_topups(self):
        before = self.mark(cash=450 * MICRO, DUST=1000)
        self.assertEqual(before["positions"], [])
        self.assertFalse(self.b.can_enter("DUST", 25, NOW))
        after = self.mark(cash=5000 * MICRO, native=NATIVE * 3)
        self.assertEqual(before["equity"], after["equity"])
        self.assertEqual(after["unrealized"], 0)
        self.assertEqual(after["cash"], 450)

    def test_withdrawals_reduce_available_equity_without_becoming_trading_losses(self):
        self.mark()
        view = self.mark(cash=474 * MICRO, now=NOW + 1)
        self.assertEqual(view["cash"], 474)
        self.assertEqual(view["equity"], 475)
        self.assertEqual(view["capital"], 500)
        self.assertEqual(view["external_debits_usd"], 25)
        self.assertEqual(view["external_usdc_raw"], 25 * MICRO)
        self.assertEqual(view["external_lamports"], 0)
        self.assertEqual(view["trading_pnl"], 0)
        self.assertEqual(view["realized"], 0)
        self.assertEqual(view["unrealized"], 0)
        self.assertEqual(view["equity_curve"][-1]["trading_pnl"], 0)
        self.assertTrue(self.b.can_enter("A", 47.50, NOW + 1))
        self.assertFalse(self.b.can_enter("A", 47.500001, NOW + 1))
        self.b = Book(self.path, OWNER)
        self.assertEqual(self.b.snapshot()["last_external_debit"],
                         dict(at=NOW + 1, usd=25, usdc_raw=25 * MICRO, lamports=0))
        frozen = self.mark(cash=424 * MICRO - 1, now=NOW + 2)
        self.assertEqual(frozen["halt_until"], NOW + 2 + DAY)
        self.assertEqual(frozen["trading_pnl"], 0)
        self.assertEqual(frozen["external_debits_usd"], 75.000001)
        restored = self.mark(cash=499 * MICRO, now=NOW + 3)
        self.assertEqual(restored["external_debits_usd"], 75.000001)
        self.assertEqual(restored["equity"], 424.999999)
        self.assertEqual(restored["trading_pnl"], 0)
        self.assertFalse(self.b.can_enter("A", 25, NOW + 3))

    def test_debits_use_observed_rates_but_leave_real_market_changes_in_pnl(self):
        self.mark()
        changes = dict(cash=474 * MICRO, native=5_000_000, fx=.999, sol=110)
        v = self.mark(**changes, now=NOW + 1)
        self.assertEqual(v["external_debits_usd"], 25.525)
        self.assertEqual(v["last_external_debit"]["lamports"], 5_000_000)
        self.assertEqual(v["last_external_debit"]["usdc_raw"], 25 * MICRO)
        self.assertEqual(v["trading_pnl"], -.399)
        self.assertEqual(v["unrealized"], -.399)
        repeat = self.mark(**changes, now=NOW + 2)
        self.assertEqual(repeat["last_external_debit"], v["last_external_debit"])
        self.assertEqual(repeat["external_debits_usd"], v["external_debits_usd"])
        self.assertEqual(repeat["trading_pnl"], v["trading_pnl"])

    def test_untracked_surplus_and_restored_gas_are_not_withdrawals(self):
        self.mark(cash=490 * MICRO)
        self.mark(cash=500 * MICRO, native=15_000_000)
        view = self.mark(cash=495 * MICRO, native=12_000_000)
        self.assertEqual(view["external_debits_usd"], 0)
        self.assertIsNone(view["last_external_debit"])
        self.mark(cash=490 * MICRO, native=5_000_000)
        wallet = balances(490 * MICRO, native=NATIVE)
        self.b.observe(wallet, {}, NOW, sol_price=100)
        restored = self.b.reallocate_gas(wallet, 100, NOW)
        self.assertEqual(restored["external_debits_usd"], .5)
        self.assertEqual(restored["external_lamports"], 5_000_000)
        self.assertEqual(restored["trading_pnl"], 0)
        view = self.mark(cash=489_500_000, native=NATIVE)
        self.assertEqual(view["retired_usdc_raw"], 0)
        self.assertEqual(view["external_debits_usd"], .5)
        self.assertEqual(view["external_usdc_raw"], 0)
        self.assertEqual(view["trading_pnl"], 0)

    def test_sale_and_withdrawal_each_count_once_under_legacy_ledger_upgrade(self):
        self.mark()
        self.buy()
        payload = json.loads(self.path.read_text())
        state = payload["state"]
        state["version"] = 1
        del state["risk_mode"]
        for key in ("external_debits_usd", "external_usdc_raw", "external_lamports", "last_external_debit"):
            del state[key]
        state["lots"]["A"].pop("program")
        for point in state["equity_curve"]:
            point.pop("external_debits_usd")
            point.pop("trading_pnl")
        self.path.write_text(json.dumps(payload))
        with self.assertRaises(ValueError):
            Book(self.path, OWNER)  # Old checksums remain mandatory before migration.
        payload["checksum"] = fingerprint(state)
        self.path.write_text(json.dumps(payload))
        original = self.path.read_bytes()
        self.b = Book(self.path, OWNER)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.b.snapshot()["external_debits_usd"], 0)
        self.mark({"A": .80}, cash=474 * MICRO, A=25 * MICRO)
        self.b.apply("sale", "A", "A", "HARD_STOP", receipt(20 * MICRO, -25 * MICRO, fee=5000), NOW)
        view = self.mark(cash=474 * MICRO, native=NATIVE - 5000, now=NOW + 1)
        self.assertEqual(view["external_debits_usd"], 20)
        self.assertEqual(view["external_lamports"], 0)
        self.assertEqual(view["realized"], -5.0005)
        self.assertEqual(view["unrealized"], 0)
        self.assertEqual(view["trading_pnl"], -5.0005)
        self.assertEqual(len(view["history"]), 2)
        upgraded = json.loads(self.path.read_text())
        self.assertEqual(upgraded["state"]["version"], 3)
        self.assertEqual(upgraded["state"]["risk_mode"], FIXED)
        upgraded["state"].pop("last_external_debit")
        upgraded["checksum"] = fingerprint(upgraded["state"])
        self.path.write_text(json.dumps(upgraded))
        with self.assertRaises(ValueError):
            Book(self.path, OWNER)

    def test_quarantine_prevents_entry_or_managed_token_misclassification(self):
        account = balances() | {"quarantined": {"account": "A"}}
        self.b.observe(account, {}, NOW, sol_price=100)
        self.assertFalse(self.b.can_enter("A", 25, NOW))
        self.assertTrue(self.b.can_enter("B", 25, NOW))
        self.buy("B")
        bad = balances(400 * MICRO, B=25 * MICRO) | {"quarantined": {"account": "B"}}
        with self.assertRaises(ValueError):
            self.b.observe(bad, {}, NOW + 1, sol_price=100)
        self.assertEqual(self.b.snapshot()["external_debits_usd"], 0)
        self.assertEqual(self.b.snapshot()["cash"], 474)

    def test_restore_fees_rounds_up_and_never_increases_marked_equity_or_pnl(self):
        self.mark(fx=.995)
        self.mark(native=0, fx=.995)
        wallet = balances()
        before = self.b.observe(wallet, {}, NOW, sol_price=100, usdc_price=.995)
        self.assertEqual(before["lamports"], 0)
        self.assertFalse(self.b.can_enter("A", 30, NOW))
        view = self.b.reallocate_gas(wallet, 100, NOW)
        self.assertEqual(view["gas_allowance"], NATIVE)
        self.assertEqual(view["lamports"], NATIVE)
        self.assertEqual(view["last_gas"]["retired_usdc_raw"], 1_005_026)
        self.assertEqual(view["usdc_raw"], 499 * MICRO - 1_005_026)
        self.assertLessEqual(view["equity"], before["equity"])
        self.assertLessEqual(view["unrealized"], before["unrealized"])
        self.assertEqual(view["realized"], before["realized"])
        self.assertFalse(self.b.can_enter("A", 30, NOW))
        self.b = Book(self.path, OWNER)
        observed = self.b.observe(wallet, {}, NOW, sol_price=100, usdc_price=.995)
        self.assertEqual(observed["equity"], view["equity"])
        self.assertTrue(self.b.can_enter("A", 30, NOW))
        with self.assertRaises(ValueError):
            self.b.reallocate_gas(wallet, 100, NOW)
        self.mark(native=NATIVE - 1, fx=.995)
        self.mark(fx=.995)
        second = self.b.reallocate_gas(wallet, 100, NOW)
        self.assertEqual(second["retired_usdc_raw"], 1_005_027)
        self.assertLess(second["equity"], view["equity"])

    def test_gas_restore_requires_current_account_same_prices_and_unchanged_holdings(self):
        self.mark()
        self.buy(fee=5_000)
        wallet = balances(cash=474 * MICRO, A=25 * MICRO)
        self.b.observe(wallet, {"A": 1}, NOW, sol_price=100)
        baseline = self.path.read_bytes()
        for diff in ({"owner": "other"}, {"slot": 9}, {"slot": 11}, {"usdc": 474 * MICRO + 1},
                     {"lamports": NATIVE - 1},
                     {"lamports": NATIVE + 1}, {"lamports": NATIVE - 5000}, {"tokens": {}},
                     {"tokens": balances(A=25 * MICRO - 1)["tokens"]}):
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                self.b.reallocate_gas(wallet | diff, 100, NOW)
        with self.assertRaises(ValueError):
            self.b.reallocate_gas(wallet, 100.01, NOW)
        with self.assertRaises(ValueError):
            self.b.reallocate_gas(wallet, 100, NOW + FRESH + 1)
        self.assertEqual(self.path.read_bytes(), baseline)
        after = self.b.reallocate_gas(wallet, 100, NOW)
        self.assertEqual(after["positions"][0]["raw"], 25 * MICRO)
        self.assertEqual(after["retired_usdc_raw"], 500)
        self.assertEqual(after["capital"], 500)
        self.assertEqual(len(after["history"]), 1)
        self.assertEqual(after["stale"], ["A"])

    def test_gas_restore_rejects_large_targets_unfunded_accounts_and_freezes(self):
        self.mark(native=0)
        with self.assertRaises(ValueError):
            self.b.reallocate_gas(balances(), 100, NOW)
        funded = self.mark(cash=495 * MICRO, native=50_000_000)
        self.assertEqual(funded["gas_allowance"], 30_000_000)
        self.mark(cash=495 * MICRO, native=0)
        self.mark(cash=495 * MICRO, native=30_000_001)
        with self.assertRaises(ValueError):
            self.b.reallocate_gas(balances(cash=495 * MICRO, native=30_000_001), 100, NOW)
        self.mark(cash=420 * MICRO, native=NATIVE)
        with self.assertRaises(ValueError):
            self.b.reallocate_gas(balances(cash=420 * MICRO, native=NATIVE), 100, NOW)
        self.assertEqual(self.b.snapshot()["halt_until"], NOW + DAY)

    def test_gas_restore_rejects_unregistered_usdc_and_preserves_nominal_cap(self):
        self.mark(cash=490 * MICRO, fx=1.005)
        self.mark(cash=490 * MICRO, native=0, fx=1.005)
        excess = balances(cash=490 * MICRO + 1)
        self.b.observe(excess, {}, NOW, sol_price=100, usdc_price=1.005)
        with self.assertRaises(ValueError):
            self.b.reallocate_gas(excess, 100, NOW)
        wallet = balances(cash=490 * MICRO)
        prior = self.b.observe(wallet, {}, NOW, sol_price=100, usdc_price=1.005)
        self.assertEqual(self.b.reallocate_gas(wallet, 100, NOW)["cash"], 489)
        self.assertLessEqual(self.b.snapshot()["equity"], prior["equity"])

    def test_bound_owner_replay_after_restart_and_corrupt_file(self):
        self.mark()
        self.assertTrue(self.buy())
        self.b = Book(self.path, OWNER)
        self.assertFalse(self.buy())
        self.assertEqual(len(self.b.snapshot()["history"]), 1)
        self.assertFalse(self.b.can_enter("B", 25, NOW))
        with self.assertRaises(ValueError):
            self.buy(cash=-26 * MICRO)
        with self.assertRaises(ValueError):
            Book(self.path, "someone else")
        malformed = json.loads(self.path.read_text())
        malformed["state"]["usdc"] += MICRO
        for data in (json.dumps(malformed), "{}", "{", "[]", "null"):
            self.path.write_text(data)
            with self.assertRaises(ValueError):
                Book(self.path, OWNER)
            with self.assertRaises(ValueError):
                self.mark({"A": 1}, A=25 * MICRO)
            self.assertEqual(self.path.read_text(), data)

    def test_atomic_failure_does_not_advance_receipt_or_allow_orders(self):
        self.mark()
        baseline = self.path.read_bytes()
        with patch("live.book.write", side_effect=OSError("fixture")):
            with self.assertRaises(OSError):
                self.buy()
        self.assertEqual(self.path.read_bytes(), baseline)
        self.assertEqual(self.b.held(), [])
        self.assertFalse(self.b.can_enter("B", 25, NOW))
        self.assertTrue(self.buy())

    def test_marker_protects_missing_ledger_and_live_file_changes(self):
        self.mark()
        marker = self.path.with_name(self.path.name + ".created")
        self.assertTrue(marker.exists())
        payload = self.path.read_bytes()
        self.path.unlink()
        with self.assertRaises(ValueError):
            Book(self.path, OWNER)
        with self.assertRaises(ValueError):
            self.b.can_enter("A", 25, NOW)
        with self.assertRaises(ValueError):
            self.mark()
        self.assertFalse(self.path.exists())
        self.path.write_bytes(payload)
        marker.write_text("{}")
        with self.assertRaises(ValueError):
            Book(self.path, OWNER)
        marker.unlink()
        with self.assertRaises(ValueError):
            Book(self.path, OWNER)

    def test_stagnant_slot_and_unmanaged_holdings_fail_closed(self):
        self.mark(A=1)
        self.assertFalse(self.b.can_enter("A", 25, NOW))
        for _ in range(2):
            with self.assertRaises(ValueError):
                self.buy()
        self.b = Book(self.path, OWNER)
        with self.assertRaises(ValueError):
            self.mark(slot=10, now=NOW + FRESH + 1)
        self.mark(slot=11, now=NOW + FRESH + 1)
        self.assertTrue(self.b.can_enter("A", 25, NOW + FRESH + 1))

    def test_one_raw_unit_can_close_without_rounding_to_zero(self):
        self.mark()
        self.buy(units=1)
        self.mark({"A": 30_000_000}, cash=474 * MICRO, A=1)
        self.assertEqual(self.b.exits(NOW), [{"mint": "A", "action": TP1, "raw": 1}])
        self.b.apply("close", "A", "A", TP1, receipt(30 * MICRO, -1), NOW)
        self.assertEqual(self.b.held(), [])
        self.assertEqual(self.b.snapshot()["realized"], 5)

    def test_saved_intent_survives_restart_and_late_finalization(self):
        self.mark()
        self.b = Book(self.path, OWNER)
        self.assertFalse(self.b.can_enter("A", 25, NOW + 60))
        self.b.apply("pending-buy", "A", "A", "BUY", receipt(slot=100), NOW + 60)
        with self.assertRaises(ValueError):
            self.b.apply("unmarked", "B", "B", "BUY", receipt(mint="B", slot=101), NOW + 61)
        self.mark({"A": .8}, now=NOW + 61, A=25 * MICRO, cash=474 * MICRO, slot=101)
        self.b = Book(self.path, OWNER)
        self.assertEqual(self.b.exits(NOW + 120), [])
        sale = receipt(20 * MICRO, -25 * MICRO, slot=150)
        self.assertTrue(self.b.apply("pending-stop", "A", "A", "HARD_STOP", sale, NOW + 120))
        self.assertEqual(self.b.snapshot()["realized"], -5)
        self.assertFalse(self.b.apply("pending-stop", "A", "A", "HARD_STOP", sale, NOW + 150))

    def test_no_exit_receipt_without_a_matching_persisted_trigger(self):
        self.mark()
        self.buy()
        for price in (1, 1.21, None):
            self.mark({"A": price}, cash=474 * MICRO, A=25 * MICRO)
            with self.assertRaises(ValueError):
                self.b.apply("bad", "A", "A", "HARD_STOP", receipt(20 * MICRO, -25 * MICRO), NOW)
        self.assertEqual(self.b.held(), ["A"])

    def test_fresh_profit_recheck_matches_trigger_and_exact_net_proceeds_without_mutating(self):
        self.mark()
        self.buy()
        before = self.mark({"A": 1.21}, cash=474 * MICRO, A=25 * MICRO)
        request = self.b.exits(NOW)[0]
        baseline = self.path.read_bytes()
        valid = self.b.exit_still_valid
        self.assertTrue(valid(request, 1.20, 15_000_500, 5_000, NOW + 1))
        self.assertFalse(valid(request, 1.20, 15_000_499, 5_000, NOW + 1))
        self.assertFalse(valid(request, 1.19, 15_000_500, 5_000, NOW + 1))
        self.assertFalse(valid(request, 1.20, 15_000_500, 5_000, NOW))
        self.assertFalse(valid(request, 1.20, 15_000_500, 5_000, NOW + FRESH + 1))
        for change in ({"mint": "B"}, {"action": TP2}, {"raw": 12_500_001}, {"raw": 12_500_000.0}):
            self.assertFalse(valid(request | change, 1.20, 15_000_500, 5_000, NOW + 1))
        self.assertEqual(self.b.snapshot(), before)
        self.assertEqual(self.path.read_bytes(), baseline)
        self.b.apply("exit1", "A", "A", TP1, receipt(15 * MICRO, -12_500_000), NOW + 1)
        self.mark({"A": 1.5}, cash=489 * MICRO, A=12_500_000, fx=.995, now=NOW + 1)
        second = self.b.exits(NOW + 1)[0]
        self.assertFalse(valid(second, 1.5, 8_750_000, 0, NOW + 2))
        self.assertTrue(valid(second, 1.5, 8_793_970, 0, NOW + 2))
        self.assertFalse(valid(second, 1.30, 9_000_000, 0, NOW + 2))

    def test_partial_sale_reconciled_after_restart_keeps_verified_high(self):
        self.mark()
        self.buy()
        self.mark({"A": 1.21}, cash=474 * MICRO, A=25 * MICRO)
        request, = self.b.exits(NOW)
        self.assertEqual(self.b.slot_at, NOW)
        self.assertTrue(self.b.exit_still_valid(request, 1.35, 16_700_000, 5000, NOW + 1))
        self.assertEqual(self.b.snapshot()["positions"][0]["high"], 1.21)
        self.b = Book(self.path, OWNER)
        trade = receipt(16_800_000, -12_500_000, slot=12)
        self.assertTrue(self.b.apply("profit", "A", "A", TP1, trade, NOW+2, verified_exit_usd=1.35))
        self.b = Book(self.path, OWNER)
        self.assertFalse(self.b.apply("profit", "A", "A", TP1, trade, NOW+3, verified_exit_usd=1.35))
        lot, = self.b.snapshot()["positions"]
        self.assertEqual((lot["high"], lot["price"], lot["tier"]), (1.35, 1.21, 1))
        self.assertFalse(self.b.exits(NOW+3))
        self.mark({"A": 1.21}, cash=490_800_000, A=12_500_000, now=NOW+4)
        self.assertEqual(self.b.exits(NOW+4)[0]["action"], "TRAILING_STOP")

    def test_second_partial_keeps_original_signal_until_finality(self):
        self.mark()
        self.buy()
        self.mark({"A": 1.25}, cash=474 * MICRO, A=25 * MICRO)
        self.b.apply("first", "A", "A", TP1, receipt(15_625_000, -12_500_000), NOW+1,
                     verified_exit_usd=1.24)
        self.mark({"A": 1.41}, cash=489_625_000, A=12_500_000, now=NOW+2)
        req, = self.b.exits(NOW+2)
        self.assertEqual(req["action"], TP2)
        self.assertTrue(self.b.exit_still_valid(req, 1.60, 9_990_000, 5000, NOW+3))
        self.assertEqual(self.b.exits(NOW+3), [req])
        second = receipt(10_000_000, -6_250_000, slot=14)
        for bad in (True, 0, -1, float("nan"), "1.6"):
            with self.assertRaises(ValueError):
                self.b.apply("second", "A", "A", TP2, second, NOW+4, verified_exit_usd=bad)
        self.b = Book(self.path, OWNER)
        self.b.apply("second", "A", "A", TP2, second, NOW+4, verified_exit_usd=1.60)
        self.mark({"A": 1.41}, cash=499_625_000, A=6_250_000, now=NOW+5)
        self.assertEqual(self.b.exits(NOW+5)[0]["action"], "TRAILING_STOP")

    def test_stops_need_the_same_trigger_but_no_take_profit_hurdle(self):
        self.mark(cash=449 * MICRO)
        self.buy(cash=-40 * MICRO, units=40 * MICRO)
        self.mark({"A": .85}, A=40 * MICRO, cash=409 * MICRO)
        request = self.b.exits(NOW)[0]
        self.assertTrue(self.b.exit_still_valid(request, .8, 1, 50_000, NOW + 1))
        self.assertFalse(self.b.exit_still_valid(request, .86, 40 * MICRO, 5_000, NOW + 1))
        self.assertFalse(self.b.exit_still_valid(request, .3, 10 * MICRO, 5_000, NOW + 1))
        self.assertFalse(self.b.exit_still_valid(request, float("nan"), 1, 0, NOW + 1))

    def test_fresh_marks_and_rejection_of_bad_balance_snapshots(self):
        self.mark()
        self.buy()
        for bad in (None, True, -1, 0.0, float("nan"), float("inf"), "0.1"):
            view = self.mark({"A": bad}, cash=474 * MICRO, A=25 * MICRO)
            self.assertEqual(view["stale"], ["A"])
            self.assertFalse(self.b.can_enter("B", 25, NOW))
            self.assertEqual(self.b.exits(NOW), [])
        for kwargs in ({"slot": 9}, {"A": 0}, {"A": 26 * MICRO}, {"A": True},
                       {"sol": 0}, {"native": False}, {"now": NOW - 1}, {"cash": -1}):
            self.mark({"A": 1}, cash=474 * MICRO, A=25 * MICRO)
            self.assertTrue(self.b.can_enter("B", 25, NOW))
            with self.assertRaises(ValueError):
                self.mark({"A": 1}, **({"A": 25 * MICRO} | kwargs))
            self.assertFalse(self.b.can_enter("B", 25, NOW))
            self.assertEqual(self.b.exits(NOW), [])

    def test_automated_tiers_use_integral_raw_quantities_and_receipts(self):
        self.mark()
        self.buy(units=101)
        view = self.mark({"A": 300_000}, A=101, cash=474 * MICRO)
        self.assertEqual(view["positions"][0]["tier"], 0)
        first = [{"mint": "A", "action": TP1, "raw": 50}]
        self.assertEqual(self.b.exits(NOW), first)
        self.assertEqual(self.b.exits(NOW), first)
        self.assertEqual(self.b.exits(NOW + FRESH + 1), [])
        self.b.apply("first", "A", "A", TP1, receipt(15 * MICRO, -50), NOW)
        self.assertEqual(self.b.exits(NOW), [])
        self.b = Book(self.path, OWNER)
        view = self.mark({"A": 350_000}, A=51, cash=489 * MICRO)
        self.assertEqual(view["positions"][0]["tier"], 1)
        self.assertEqual(self.b.exits(NOW), [{"mint": "A", "action": TP2, "raw": 25}])
        self.b.apply("second", "A", "A", TP2, receipt(8_750_000, -25), NOW)
        self.mark({"A": 315_000}, A=26, cash=497_750_000)
        self.assertEqual(self.b.exits(NOW), [{"mint": "A", "action": "TRAILING_STOP", "raw": 26}])
        self.b.apply("close", "A", "A", "TRAILING_STOP", receipt(8_190_000, -26), NOW)
        view = self.b.snapshot()
        self.assertEqual(view["realized"], 6.94)
        self.assertAlmostEqual(view["unrealized"], 0.0)
        self.assertEqual(view["equity"], 506.94)
        self.assertEqual(self.b.held(), [])
        self.b = Book(self.path, OWNER)
        self.mark(cash=505_940_000, now=NOW + COOLDOWN - 1)
        self.assertFalse(self.b.can_enter("A", 25, NOW + COOLDOWN - 1))
        self.assertTrue(self.b.can_enter("A", 25, NOW + COOLDOWN))
        self.assertTrue(self.b.apply("rebuy", "A", "A", "BUY", receipt(slot=500), NOW + COOLDOWN))

    def test_raw_order_sizes_remain_exact_above_float_integer_range(self):
        units = 2**63 + 17
        self.mark()
        self.buy(units=units, decimals=9)
        wallet = balances(cash=474 * MICRO, A=units)
        wallet["tokens"]["A"]["decimals"] = 9
        self.b.observe(wallet, {"A": 0.000000004}, NOW, sol_price=100)
        self.assertEqual(self.b.exits(NOW)[0]["raw"], units // 2)
        self.b.apply("sell", "A", "A", TP1, receipt(18 * MICRO, -(units // 2), decimals=9), NOW)
        self.assertEqual(Book(self.path, OWNER).snapshot()["positions"][0]["raw"], units - units // 2)

    def test_only_receipted_changes_and_fees_no_rent_profits(self):
        self.mark()
        self.buy(fee=5000, native=-2_005_000)
        view = self.mark({"A": .85}, A=25 * MICRO, cash=474 * MICRO, native=NATIVE - 2_005_000)
        self.assertEqual(view["positions"][0]["cost"], 25.2005)
        self.assertEqual(view["equity"], 496.0495)
        self.assertEqual(self.b.exits(NOW), [{"mint": "A", "raw": 25 * MICRO, "action": "HARD_STOP"}])
        with self.assertRaises(ValueError):
            self.b.apply("exit", "A", "A", "HARD_STOP",
                         receipt(21 * MICRO, -25 * MICRO, fee=5000, native=2_000_000), NOW)
        self.b.apply("exit", "A", "A", "HARD_STOP",
                     receipt(21 * MICRO, -25 * MICRO, fee=5000, native=1_995_000), NOW)
        after = self.b.snapshot()
        self.assertEqual(after["realized"], -4.001)
        self.assertEqual(after["unrealized"], 0)
        self.assertEqual(after["equity"], 495.999)

    def test_no_more_than_three_positions_and_priority_stops(self):
        known = {}
        for i, mint in enumerate("ABC"):
            self.mark(dict.fromkeys(known, 1), cash=(499 - i * 25) * MICRO, **known)
            self.assertTrue(self.b.can_enter(mint, 25, NOW))
            self.buy(mint)
            known[mint] = 25 * MICRO
        self.mark({"A": 1.3, "B": .85, "C": 1}, cash=424 * MICRO, **known)
        self.assertFalse(self.b.can_enter("D", 25, NOW))
        self.assertEqual([x["action"] for x in self.b.exits(NOW)], ["HARD_STOP", TP1])
        with self.assertRaises(ValueError):
            self.buy("D")
        self.mark({"B": .85}, cash=424 * MICRO, **known)
        self.assertEqual([x["action"] for x in self.b.exits(NOW)], ["HARD_STOP"])

    def test_newer_exit_quote_triggering_drawdown_survives_rebound_and_restart(self):
        self.mark(cash=449 * MICRO)
        self.buy(cash=-40 * MICRO, units=40 * MICRO)
        view = self.mark({"A": .3875}, A=40 * MICRO, cash=409 * MICRO)
        self.assertEqual(view["equity"], 425.50)
        req, = self.b.exits(NOW)
        self.assertFalse(self.b.exit_still_valid(req, .3625, 14 * MICRO, 5000, NOW + 1))
        self.assertEqual(self.b.snapshot()["equity"], 424.50)
        self.assertEqual(self.b.snapshot()["halt_until"], NOW + 1 + DAY)
        self.b = Book(self.path, OWNER)
        view = self.mark({"A": .8}, A=40 * MICRO, cash=409 * MICRO, now=NOW + 3)
        self.assertEqual(view["equity"], 442)
        self.assertEqual(view["halt_until"], NOW + 1 + DAY)
        self.assertFalse(self.b.exits(NOW + 3))
        self.assertFalse(self.b.can_enter("B", 25, NOW + 3))

    def test_persistent_freeze_no_early_restart_no_deposit_reset(self):
        self.mark(cash=449 * MICRO)
        self.buy(cash=-40 * MICRO, units=40 * MICRO)
        view = self.mark({"A": .375}, A=40 * MICRO, cash=409 * MICRO)
        self.assertEqual(view["equity"], 425)
        self.assertEqual(view["halt_until"], 0)
        self.assertEqual(len(self.b.exits(NOW)), 1)
        view = self.mark({"A": .374999}, A=40 * MICRO, cash=409 * MICRO)
        self.assertEqual(view["halt_until"], NOW + DAY)
        self.assertEqual(self.b.exits(NOW), [])
        self.b = Book(self.path, OWNER)
        view = self.mark({"A": 1}, A=40 * MICRO, cash=900 * MICRO, now=NOW + DAY - 1)
        self.assertEqual(view["equity"], 450)
        self.assertFalse(self.b.can_enter("B", 25, NOW + DAY - 1))
        view = self.mark({"A": .01}, A=40 * MICRO, cash=900 * MICRO, now=NOW + DAY)
        self.assertEqual(view["halt_until"], NOW + 2 * DAY)
        view = self.mark({"A": 1}, A=40 * MICRO, cash=900 * MICRO, now=NOW + 2 * DAY)
        self.assertEqual(view["halt_until"], 0)
        self.assertTrue(self.b.can_enter("B", 25, NOW + 2 * DAY))

    def test_stop_exception_is_session_only_and_revalidates_signal_fees_and_marks(self):
        self.mark(cash=449 * MICRO)
        self.buy(cash=-40 * MICRO, units=40 * MICRO)
        v = self.mark({"A": .30}, A=40 * MICRO, cash=409 * MICRO)
        self.assertEqual((v["equity"], v["halt_until"]), (422, NOW + DAY))
        for disabled in (False, 1, "yes", None):
            self.b.protective_stops = disabled
            self.assertEqual(self.b.exits(NOW), [])
        self.b.protective_stops = True
        req, = self.b.exits(NOW)
        self.assertEqual(req, {"mint": "A", "action": "HARD_STOP", "raw": 40 * MICRO})
        self.assertFalse(self.b.can_enter("Z", 25, NOW))
        self.assertFalse(self.b.exit_still_valid(req, 1.1, 40 * MICRO, 5000, NOW + 1))
        self.assertFalse(self.b.exit_still_valid(req, .30, 0, 5000, NOW + 1))
        self.assertFalse(self.b.exit_still_valid(req, .30, 11 * MICRO, NATIVE + 1, NOW + 1))
        self.assertTrue(self.b.exit_still_valid(req, .30, 11 * MICRO, 5000, NOW + 1))
        self.assertEqual(self.b.exits(NOW + FRESH + 1), [])
        self.b = Book(self.path, OWNER)
        self.assertIs(self.b.protective_stops, False)
        self.mark({"A": .30}, A=40 * MICRO, cash=409 * MICRO, now=NOW + 2)
        self.assertFalse(self.b.exits(NOW + 2))
        self.b.protective_stops = True
        self.mark({}, A=40 * MICRO, cash=409 * MICRO, now=NOW + 3)
        self.assertFalse(self.b.exits(NOW + 3))

    def test_equity_rebound_during_stop_only_pause_cannot_start_buys_or_profit_taking(self):
        self.mark(cash=449 * MICRO)
        self.buy(cash=-40 * MICRO, units=40 * MICRO)
        self.b.protective_stops = True
        self.mark({"A": .30}, A=40 * MICRO, cash=409 * MICRO)
        view = self.mark({"A": 1.50}, A=40 * MICRO, cash=409 * MICRO, now=NOW + 1)
        self.assertGreater(view["equity"], 425)
        self.assertEqual(view["halt_until"], NOW + DAY)
        self.assertFalse(self.b.can_enter("B", 25, NOW + 1))
        self.assertFalse(self.b.exits(NOW + 1))
        take = receipt(30 * MICRO, -20 * MICRO, slot=11)
        for flag in (False, True, 1):
            with self.assertRaises(ValueError):
                self.b.apply("profit", "A", "A", TP1, take, NOW + 1, halted_stop=flag)
            with self.assertRaises(ValueError):
                self.b.apply("new", "B", "B", "BUY", receipt(mint="B", slot=11), NOW + 1, halted_stop=flag)
        self.mark({"A": 1.50}, A=40 * MICRO, cash=409 * MICRO, now=NOW + DAY)
        self.assertEqual(self.b.exits(NOW + DAY)[0]["action"], TP1)

    def test_authorized_trailing_stop_reduces_a_halted_position_only_once(self):
        self.mark()
        self.buy()
        self.mark({"A": 1.3}, A=25 * MICRO, cash=474 * MICRO)
        self.b.apply("first", "A", "A", TP1, receipt(16 * MICRO, -12_500_000), NOW)
        self.b.protective_stops = True
        self.mark({"A": 1.14}, A=12_500_000, cash=409 * MICRO, now=NOW + 1)
        req, = self.b.exits(NOW + 1)
        self.assertEqual(req["action"], "TRAILING_STOP")
        self.assertTrue(self.b.exit_still_valid(req, 1.13, 14 * MICRO, 5000, NOW + 2))
        self.assertFalse(self.b.exit_still_valid(req, 1.20, 14 * MICRO, 5000, NOW + 2))
        row = receipt(14 * MICRO, -12_500_000, slot=12)
        with self.assertRaises(ValueError):
            self.b.apply("bad", "A", "A", req["action"], row, NOW + 2)
        self.assertTrue(self.b.apply("sell", "A", "A", req["action"], row, NOW + 2, halted_stop=True))
        self.b = Book(self.path, OWNER)
        self.assertFalse(self.b.apply("sell", "A", "A", req["action"], row, NOW + 3, halted_stop=True))
        view = self.b.snapshot()
        self.assertEqual(view["halt_until"], NOW + 1 + DAY)
        self.assertTrue(view["history"][-1]["halted_stop"])
        self.assertFalse(view["positions"])
        self.assertFalse(self.b.can_enter("Z", 25, NOW + 3))

    def test_program_identity_persists_through_new_lot_and_later_sale(self):
        self.mark()
        self.b.apply("buy", "A", "A", "BUY", receipt() | {"programs": {"A": TOKEN_2022}}, NOW)
        self.b = Book(self.path, OWNER)
        self.assertEqual(self.b.snapshot()["positions"][0]["program"], TOKEN_2022)
        funds = balances(474 * MICRO, A=25 * MICRO)
        for change in ({}, {"program": TOKEN_PROGRAM}, {"program": "unrecognized"}):
            funds["tokens"]["A"].update(change)
            with self.assertRaises(ValueError):
                self.b.observe(funds, {"A": .8}, NOW, sol_price=100)
        funds["tokens"]["A"]["program"] = TOKEN_2022
        self.b.observe(funds, {"A": .8}, NOW, sol_price=100)
        sale = receipt(20 * MICRO, -25 * MICRO)
        for programs in ({}, {"A": TOKEN_PROGRAM}, {"A": TOKEN_2022, USDC: TOKEN_2022}):
            with self.assertRaises(ValueError):
                self.b.apply("sell", "A", "A", "HARD_STOP", sale | {"programs": programs}, NOW)
        self.b.apply("sell", "A", "A", "HARD_STOP", sale | {"programs": {"A": TOKEN_2022}}, NOW)
        self.assertEqual(self.b.held(), [])

    def test_failure_fee_counts_once_and_can_latch_drawdown(self):
        self.mark(cash=424 * MICRO)
        failure = dict(slot=11, success=False, fee=5000, lamports_delta=-5000, deltas={})
        self.assertTrue(self.b.apply_failed_fee("failed", failure, NOW + 1))
        view = self.b.snapshot()
        self.assertEqual(view["halt_until"], NOW + 1 + DAY)
        self.assertEqual(view["equity"], 424.9995)
        self.assertEqual(view["realized"], -.0005)
        self.assertEqual(view["history"], [])
        self.b = Book(self.path, OWNER)
        self.assertFalse(self.b.apply_failed_fee("failed", failure | {"blockTime": NOW}, NOW + 3))
        self.assertEqual(self.b.snapshot()["lamports"], NATIVE - 5000)
        with self.assertRaises(ValueError):
            self.b.apply_failed_fee("failed", failure | {"slot": 12}, NOW + 3)

    def test_bad_or_unknown_outcomes_do_not_move_balances(self):
        self.mark()
        baseline = self.path.read_bytes()
        for row in [None, {}, receipt() | {"success": False}, receipt(slot=9),
                    receipt() | {"owner": "other"}, receipt() | {"signature": "unrelated"},
                    receipt(fee=1_000_001), receipt(native=-5_000_001),
                    receipt(-24 * MICRO), receipt(-51 * MICRO), receipt(units=0),
                    receipt(units=-1), receipt(cash=1), receipt(native=1),
                    receipt() | {"deltas": {USDC: -25 * MICRO, "A": 100, "B": -1}},
                    receipt() | {"decimals": {USDC: 9, "A": 6}},
                    receipt() | {"fee": True}, receipt(decimals=19)]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.b.apply("tx", "A", "A", "BUY", row, NOW)
            self.assertEqual(self.path.read_bytes(), baseline)
        self.buy()
        self.mark({"A": 1.2}, cash=474 * MICRO, A=25 * MICRO)
        for action, qty in (("HARD_STOP", 1), (TP1, 10), (TP2, 12_500_000), ("IGNORED", 25 * MICRO)):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.b.apply("exit", "A", "A", action, receipt(21 * MICRO, -qty), NOW)
        self.assertEqual(self.b.held(), ["A"])


if __name__ == "__main__":
    unittest.main()
