"""Deterministic snapshots for the read-only spot research panel."""
import itertools
import json
import unittest
from decimal import Inexact, localcontext
from types import SimpleNamespace

from agents.spot_panel import AGENTS, VETOES, _tally, evaluate, observed_moves


NOW = 1_800_000_000.0


def snapshot(base="ETH", quote="USDT", **changes):
    fields = dict(symbol=base + quote, base=base, quote=quote, price=100.0, pct24=2.0,
                  volume=80_000_000.0, trades=60_000, bid=99.99, ask=100.01,
                  bid_usd=8_000.0, ask_usd=7_000.0, high=102.0, low=96.0,
                  vwap=98.0, at=NOW, minimum=None)
    return SimpleNamespace(**(fields | changes))


def history(at=NOW, step=65, count=24):
    return tuple((at - i * step, 100 - i * .04) for i in range(count, 0, -1))


def panel(s=None, team="majors", **changes):
    inputs = dict(s=s or snapshot(), team=team, btc=snapshot("BTC", getattr(s, "quote", "USDT")),
                  history=history(), now=NOW)
    return evaluate(**(inputs | changes))


def vote(result, agent):
    return next(v for v in result["votes"] if v["agent"] == agent)


class SpotPanelTests(unittest.TestCase):
    def check_shape(self, result):
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(set(result), {"votes", "yes", "waiting", "vetoes", "passed",
                                       "blocked", "spread_bps"})
        self.assertEqual(len(set(AGENTS)), 12)
        self.assertEqual([v["agent"] for v in result["votes"]], list(AGENTS))
        for v in result["votes"]:
            self.assertEqual(set(v), {"agent", "vote", "reason", "confidence"})
            self.assertIn(v["vote"], ("YES", "NO", "WAIT"))
            self.assertIs(type(v["confidence"]), int)
            self.assertIn(v["confidence"], range(101))
            self.assertTrue(v["reason"])
            if v["vote"] == "WAIT":
                self.assertEqual(v["confidence"], 0)
        self.assertEqual(result["yes"], sum(v["vote"] == "YES" for v in result["votes"]))
        self.assertEqual(result["waiting"], sum(v["vote"] == "WAIT" for v in result["votes"]))
        self.assertLessEqual(len(result["blocked"]), 3)
        self.assertEqual(bool(result["blocked"]), not result["passed"])

    def test_normal_capture_uses_quote_units_and_actual_elapsed_time(self):
        s = snapshot(quote="USDC")
        before = vars(s).copy()
        result = panel(s)
        self.check_shape(result)
        self.assertEqual(result, panel(s))
        self.assertEqual(before, vars(s))
        self.assertTrue(result["passed"])
        self.assertEqual(result["yes"], 12)
        self.assertEqual(result["vetoes"], [])
        self.assertEqual(result["spread_bps"], 2)
        self.assertIn("BTCUSDC", vote(result, "MARKET_RISK")["reason"])
        self.assertFalse(panel(s, btc=snapshot("BTC", "USDT"))["passed"])
        self.assertIn("325s", vote(result, "CHANGE_5M")["reason"])
        self.assertIn("910s", vote(result, "CHANGE_15M")["reason"])
        for agent in ("TURNOVER", "BEST_BID", "BEST_ASK"):
            self.assertIn("USDC", vote(result, agent)["reason"])
        self.assertNotIn("$", str(result))

    def test_no_or_incomplete_history_cannot_pass_even_with_ten_yes(self):
        for tape, waiting in (((), 2), (history(count=4), 2), (history(count=13), 1),
                              (((NOW - 900, 99), (NOW - 300, 99)), 2)):
            with self.subTest(tape=tape):
                result = panel(history=tape)
                self.check_shape(result)
                self.assertEqual(result["waiting"], waiting)
                self.assertEqual(result["yes"], 12 - waiting)
                self.assertFalse(result["passed"])
                self.assertIn("15m", " ".join(result["blocked"]))

    def test_history_is_measured_against_pair_close_time(self):
        stamp = NOW - 100
        result = panel(snapshot(at=stamp), history=history(at=stamp, step=60, count=15))
        self.assertTrue(result["passed"])
        self.assertIn("300s", vote(result, "CHANGE_5M")["reason"])
        self.assertIn("900s", vote(result, "CHANGE_15M")["reason"])
        self.assertLess(vote(result, "ACTIVITY")["confidence"], 100)

    def test_gaps_apply_only_to_windows_they_cross(self):
        tape = history()
        self.assertTrue(panel(history=tape[:3] + tape[5:])["passed"])
        for series, waiting in ((tape[:-2], 2), (tape[:-10] + tape[-8:], 1)):
            result = panel(history=series)
            self.assertFalse(result["passed"])
            self.assertEqual(result["waiting"], waiting)
            self.assertIn("gap", result["blocked"][0])
        self.assertTrue(panel(history=history(step=150, count=6))["passed"])
        self.assertFalse(panel(history=history(step=151, count=7))["passed"])

    def test_duplicate_observations_never_supply_missing_time(self):
        tape = history()
        self.assertEqual(panel(history=tape + (tape[-1], (NOW, 100))), panel())
        self.assertEqual(panel(history=(tape[-1],) * 50)["waiting"], 2)
        self.assertEqual(panel(history=tape + ((NOW - 65, 101),))["waiting"], 2)
        self.assertEqual(panel(history=tape[:-2] + ((NOW, 100),))["waiting"], 2)

    def test_displayed_moves_share_exact_voting_anchors(self):
        tape, s = history(), snapshot()
        short, long = observed_moves(tape, s)
        self.assertAlmostEqual(short, 100 * (100 / 99.8 - 1))
        self.assertAlmostEqual(long, 100 * (100 / 99.44 - 1))
        partial = tape[:-10] + tape[-8:]
        self.assertEqual(observed_moves(partial, s), (short, None))
        self.assertEqual(observed_moves(tape[:-2], s), (None, None))
        self.assertEqual(observed_moves(tape, None), (None, None))
        self.assertEqual(observed_moves(tape, snapshot(price=float("inf"))), (None, None))

    def test_history_must_have_real_anchors_close_to_each_target(self):
        # No 5m anchor in the accepted window, despite a valid 15m reading.
        tape = tuple((NOW - age, 99.5) for age in (900, 800, 700, 600, 500, 400, 280, 150, 65))
        result = panel(history=tape)
        self.assertEqual(vote(result, "CHANGE_5M")["vote"], "WAIT")
        self.assertEqual(vote(result, "CHANGE_15M")["vote"], "YES")
        self.assertFalse(result["passed"])

    def test_history_checks_are_separate_and_use_observed_prices(self):
        for age, name in ((325, "CHANGE_5M"), (910, "CHANGE_15M")):
            for observed in (101.0, 100.0, 90.0):
                tape = tuple((t, observed if NOW - t == age else p) for t, p in history())
                result = panel(history=tape)
                self.assertEqual(vote(result, name)["vote"], "NO")
                self.assertEqual(result["yes"], 11)
                self.assertEqual(result["waiting"], 0)

    def test_bad_history_fails_closed(self):
        for tape in (None, "invalid", tuple(reversed(history())), history() + ((NOW + 1, 10),),
                     history() + (None,), history() + ((),), history() + ((NOW - 1, False),),
                     history() + ((NOW - 1, float("nan")),), history() + ((NOW - 1, 0),)):
            with self.subTest(tape=tape):
                result = panel(history=tape)
                self.check_shape(result)
                self.assertFalse(result["passed"])
                self.assertGreater(result["waiting"], 0)

    def test_bad_candidate_inputs_fail_closed_and_stay_json_safe(self):
        for field in ("at", "volume", "price", "trades", "pct24", "bid", "ask",
                      "bid_usd", "ask_usd", "high", "low", "vwap", "minimum"):
            for value in (True, float("nan"), float("inf"), -float("inf"), "1", 10**500):
                with self.subTest(field=field, value=value):
                    result = panel(snapshot(**{field: value}))
                    self.check_shape(result)
                    self.assertFalse(result["passed"])
                    self.assertIn("LIQUIDITY_DATA", result["vetoes"])
        for s in (None, object(), snapshot(symbol="OTHERUSDT"), snapshot(quote="EUR"),
                  snapshot("USDT"), snapshot(""), snapshot(low=100, high=100),
                  snapshot(vwap=110), snapshot(high=99), snapshot(trades=1234.5),
                  snapshot(bid=100.01), snapshot(bid=103), snapshot(pct24=-100),
                  snapshot(price=0), snapshot(minimum=-1)):
            result = evaluate(s, "majors", snapshot("BTC"), history(), NOW)
            self.check_shape(result)
            self.assertFalse(result["passed"])
            self.assertIsNone(result["spread_bps"])

    def test_stale_future_and_invalid_clocks(self):
        self.assertTrue(panel(now=NOW + 120)["passed"])
        for now in (NOW + 120.01, NOW - 1, True, None, float("nan"), float("inf")):
            result = panel(now=now)
            self.assertFalse(result["passed"])
            self.assertEqual(result["yes"], 0)

    def test_btc_reference_is_mandatory_and_must_be_valid(self):
        for btc in (None, object(), snapshot("SOL"), snapshot("BTC", at=NOW - 121),
                    snapshot("BTC", at=NOW + 1), snapshot("BTC", pct24=float("nan"))):
            result = panel(btc=btc)
            self.check_shape(result)
            self.assertEqual(result["yes"], 11)
            self.assertEqual(result["waiting"], 1)
            self.assertEqual(result["vetoes"], ["MARKET_RISK"])
            self.assertFalse(result["passed"])

    def test_market_and_liquidity_vetoes_override_high_vote_counts(self):
        crash = snapshot("BTC", pct24=-4.01, low=94, high=106)
        wide = snapshot(bid=99.97, ask=100.03)
        for result, vetoes in ((panel(btc=crash), ["MARKET_RISK"]),
                               (panel(wide), ["LIQUIDITY_DATA"]),
                               (panel(wide, btc=crash), list(VETOES))):
            self.check_shape(result)
            self.assertEqual(result["yes"], 12 - len(vetoes))
            self.assertEqual(result["vetoes"], vetoes)
            self.assertFalse(result["passed"])
        self.assertTrue(panel(btc=snapshot("BTC", pct24=-4))["passed"])

    def test_liquidity_rejects_thin_dislocated_and_weak_markets(self):
        for fields in (dict(bid_usd=999.9), dict(ask_usd=999.9),
                       dict(trades=9_999), dict(volume=4_999_999),
                       dict(bid=98.99, ask=99.01)):
            result = panel(snapshot(**fields))
            self.assertGreaterEqual(result["yes"], 10)
            self.assertEqual(result["vetoes"], ["LIQUIDITY_DATA"])
            self.assertFalse(result["passed"])
        self.assertTrue(panel(snapshot(bid=99.975, ask=100.025))["passed"])
        self.assertFalse(panel(snapshot(bid=99.975, ask=100.0250001))["passed"])

    def test_ten_yes_boundary_and_individual_healthy_side_votes(self):
        for volume, expected, passed in ((25_000_000, 10, True), (24_999_999, 9, False)):
            result = panel(snapshot(bid_usd=1000, ask_usd=4999, volume=volume))
            self.check_shape(result)
            self.assertEqual(result["yes"], expected)
            self.assertEqual(result["vetoes"], [])
            self.assertEqual(result["passed"], passed)
            for side in ("BEST_BID", "BEST_ASK"):
                self.assertEqual(vote(result, side)["vote"], "NO")

    def test_close_misses_remain_visible_regardless_of_decimal_context(self):
        with localcontext() as context:
            context.prec = 2
            context.traps[Inexact] = True
            wide = panel(snapshot(bid=99.975, ask=100.0250001))
            thin = panel(snapshot(bid_usd=999.99, ask_usd=4999.99))
            weak = panel(btc=snapshot("BTC", pct24=-4.0001))
        self.assertIn(">5 bps", wide["blocked"][0])
        self.assertIn("<1,000", thin["blocked"][0])
        self.assertIn("<5,000", vote(thin, "BEST_ASK")["reason"])
        self.assertIn("<-4.00%", weak["blocked"][0])

    def test_price_metrics_use_distinct_observations(self):
        for fields, name in ((dict(pct24=0), "DIRECTION"), (dict(high=104), "RANGE_POSITION"),
                             (dict(vwap=100), "VWAP"), (dict(low=93), "OVEREXTENSION")):
            result = panel(snapshot(**fields))
            self.assertEqual(result["yes"], 11)
            self.assertEqual(vote(result, name)["vote"], "NO")

    def test_teams_have_distinct_spread_and_volatility_limits(self):
        # Exercise effective thresholds through evaluate, without inspecting the rule table.
        teams = ("majors", "networks", "scaling", "defi", "ai", "infrastructure",
                 "gaming", "payments", "memes")
        spreads, spans = set(), set()
        for team in teams:
            self.assertTrue(panel(team=team)["passed"])
            spreads.add(next(n for n in range(1, 20) if "LIQUIDITY_DATA" in panel(
                snapshot(bid=100 - n / 200, ask=100 + n / 200), team)["vetoes"]))
            spans.add(next(n for n in range(10, 40) if "MARKET_RISK" in panel(
                snapshot(high=96 + n, vwap=100), team)["vetoes"]))
        self.assertEqual(len(spreads), len(teams))
        self.assertEqual(len(spans), len(teams))
        self.assertFalse(panel(team="memes", btc=snapshot("BTC", pct24=-3))["passed"])
        self.assertTrue(panel(team="majors", btc=snapshot("BTC", pct24=-3))["passed"])

    def test_observation_only_and_unknown_teams_never_qualify(self):
        for team, base in (("stable", "USDC"), ("other", "ABC"), ("majors", "代币"),
                           ("unknown", "ETH"), ("", "ETH"), (None, "ETH"), ([], "ETH")):
            result = panel(snapshot(base), team)
            self.check_shape(result)
            self.assertFalse(result["passed"])
            self.assertEqual(result["yes"], 0)
            self.assertIn("observation only", result["blocked"][0])
            self.assertEqual(result["spread_bps"], 2)

    def test_all_binary_ballots_and_single_waits(self):
        votes = panel()["votes"]
        for choices in itertools.product(("YES", "NO"), repeat=12):
            result = _tally([dict(v, vote=c) for v, c in zip(votes, choices)], 2.0)
            expected = choices.count("YES") >= 10 and choices[:2] == ("YES", "YES")
            self.assertEqual(result["passed"], expected)
        for i in range(12):
            waiting = [dict(v, vote="WAIT") if j == i else v for j, v in enumerate(votes)]
            self.assertFalse(_tally(waiting, 2.0)["passed"])
