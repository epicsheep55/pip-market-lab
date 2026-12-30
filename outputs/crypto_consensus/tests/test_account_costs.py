"""The public rent quote can refine an approved amount, never remove a risk check."""
from __future__ import annotations

import time
import unittest
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import AsyncMock

from live.admission import Blocked, _amount, check_debit, Intent
from live.exchange import measure_rent
from live.preflight import FEE_CAP, RENT_CAP
from live.session import Session
from live.tokens import TOKEN_2022, TOKEN_PROGRAM
from tests.test_admission import FakeBook, funded_balance


class AccountCosts(unittest.IsolatedAsyncioTestCase):
    async def test_only_known_sizes_and_no_address_in_requests(self):
        for program, values, total, sizes in [
            (TOKEN_PROGRAM, [754475], 1508950, [165]),
            (TOKEN_2022, [754475, 767350], 1521825, [165, 170])
        ]:
            rpc = SimpleNamespace(call=AsyncMock(side_effect=values))
            self.assertEqual(await measure_rent(rpc, program), total)
            self.assertEqual([c.args for c in rpc.call.await_args_list], [
                ("getMinimumBalanceForRentExemption", [n, {"commitment": "confirmed"}])
                for n in sizes])

    async def test_no_estimates_from_unsupported_or_inconsistent_rent(self):
        rpc = SimpleNamespace(call=AsyncMock())
        with self.assertRaises(Blocked):
            await measure_rent(rpc, "")
        rpc.call.assert_not_called()
        for values in ([1, 0], [True, 123], [123, False], [754475, 754474], [2500001, 2500001],
                       [0], [-1], [0.5], ["1"], [None], [{}], [754475, None], [1, RENT_CAP]):
            rpc.call = AsyncMock(side_effect=values)
            with self.subTest(values=values), self.assertRaises(Blocked):
                await measure_rent(rpc, TOKEN_2022)

    async def test_reserved_cost_is_tied_to_one_immutable_order_and_expires(self):
        key = ("first", 3, "test", TOKEN_2022)
        s = SimpleNamespace(_reservation=None)
        with self.assertRaises(Blocked):
            await Session._checked_rent(s, *key)
        s._reservation = key, time.time(), 1521825
        self.assertEqual(await Session._checked_rent(s, *key), 1521825)
        for i, different in enumerate(("second", 4, "other", TOKEN_PROGRAM)):
            with self.assertRaises(Blocked):
                await Session._checked_rent(s, *key[:i], different, *key[i+1:])
        for stamp in (time.time()-31, time.time()+10):
            s._reservation = key, stamp, 1521825
            with self.assertRaises(Blocked):
                await Session._checked_rent(s, *key)

    def test_reserve_cannot_bypass_the_original_minimum_or_fixed_profile(self):
        book = FakeBook()
        with self.assertRaises(Blocked):
            _amount(.80, book.snapshot(), rent=1_508_950)
        book.view.update(funded_balance())
        for bad in (0, False, True, None, 100.0, -1, '1', RENT_CAP+1):
            with self.assertRaises(Blocked):
                _amount(.80, book.snapshot(), rent=bad)
        book.view["equity"] = 6
        with self.assertRaisesRegex(Blocked, "minimum ticket"):
            _amount(.6, book.snapshot(), rent=1_508_950)

    def test_measured_reserve_cannot_exceed_amount_or_current_equity_limit(self):
        book = FakeBook()
        book.view.update(funded_balance())
        for sol in (30., 59.66, 65., 72.):
            for rate in (.995, .99999, 1., 1.00001, 1.005):
                for rent in (1_508_950, 1_521_825, 4_078_560, RENT_CAP):
                    for target in (.40, .45, .60, .80):
                        book.view["sol_price"] = sol
                        amount = _amount(target, book.snapshot(), rate, rent=rent)
                        principal = D(amount)/10**6
                        true_price = D(str(rate))
                        self.assertGreaterEqual(min(true_price, D(1))*principal, D(".4"))
                        self.assertLessEqual(principal*true_price, D(str(target))+D(".0000011")
                                             if target > .4 or rate <= 1 else D(".4")*true_price)
                        cost = principal*max(true_price, D(1)) + D(rent+FEE_CAP)*D(str(sol))/10**9
                        self.assertLessEqual(cost, D(".8"))

    def test_real_stop_check_still_refuses_poor_routes(self):
        for principal, result in (("7", False), ("8", True), ("9", True)):
            book = FakeBook()
            book.view.update(funded_balance(principal))
            size = float(principal)/10
            measured = 1_521_825
            amount = _amount(size, book.snapshot(), rent=measured)
            order = Intent("sample", "TST", "BUY", amount, 1., None)
            def check():
                check_debit(book, order, 6, amount*99//100, FEE_CAP, measured,
                            reverse_minimum=amount*975//1000)
            if result:
                check()
            else:
                with self.assertRaisesRegex(Blocked, "hard stop"):
                    check()
