"""Offline checks for the spot research taxonomy."""
from unittest import TestCase

from data.spot_teams import MANDATES, TEAM_IDS, TITLES, _SYMBOLS, team_for


class SpotTeams(TestCase):
    def test_order_and_labels(self):
        self.assertEqual(TEAM_IDS, (
            "majors", "networks", "scaling", "defi", "ai", "infrastructure",
            "gaming", "payments", "memes", "other", "stable",
        ))
        self.assertEqual(tuple(TITLES), TEAM_IDS)
        self.assertEqual(tuple(MANDATES), TEAM_IDS)
        self.assertEqual(len(set(TITLES.values())), len(TEAM_IDS))
        for team in TEAM_IDS:
            with self.subTest(team=team):
                self.assertTrue(TITLES[team].strip())
                self.assertTrue(MANDATES[team].endswith("."))
                self.assertEqual(MANDATES[team].count("."), 1)
                self.assertNotRegex(TITLES[team] + MANDATES[team], r"[:;]")
        self.assertIn("reference only", MANDATES["stable"])

    def test_symbol_sets_are_disjoint_and_reachable(self):
        self.assertEqual(set(_SYMBOLS), set(TEAM_IDS) - {"other"})
        seen = set()
        for team, symbols in _SYMBOLS.items():
            self.assertTrue(symbols)
            self.assertFalse(seen & symbols, f"Multiple teams for {seen & symbols}")
            seen.update(symbols)
            for symbol in symbols:
                with self.subTest(team=team, symbol=symbol):
                    self.assertEqual(team_for(symbol), team)
                    self.assertEqual(team_for(" " + symbol.lower() + "\t"), team)

    def test_representative_assets(self):
        examples = {
            "majors": "BTC ETH SOL XRP BNB",
            "networks": "ADA AVAX SUI TON DOT NEAR TRX HBAR",
            "scaling": "ARB OP POL STRK STX ZK",
            "defi": "UNI AAVE 1INCH JUP PENDLE ONDO CAKE",
            "ai": "TAO FET RENDER VIRTUAL",
            "infrastructure": "LINK FIL AR PYTH GRT",
            "gaming": "AXS IMX GALA SAND MANA RONIN",
            "payments": "LTC BCH XLM DASH",
            "memes": "DOGE SHIB BONK PEPE PENGU WIF TRUMP FLOKI NEIRO",
            "stable": "USD EUR BRL TRY USDC USDT FDUSD U DAI TUSD PAXG XAUT WBTC WBETH",
        }
        for team, symbols in examples.items():
            for symbol in symbols.split():
                with self.subTest(symbol=symbol):
                    self.assertEqual(team_for(symbol), team)

    def test_meme_units_are_explicit(self):
        for symbol in ("1MBABYDOGE", "1000CAT", "1000CHEEMS", "1000PEPE", "1000BONK"):
            with self.subTest(symbol=symbol):
                self.assertEqual(team_for(symbol), "memes")
        for symbol in ("1000UNKNOWN", "1000BTC", "10001INCH", "1MSOMETHING"):
            with self.subTest(symbol=symbol):
                self.assertEqual(team_for(symbol), "other")

    def test_governance_tokens_are_distinct_from_reference_assets(self):
        for symbol in ("USDE", "USDS", "USD0", "USD1", "FRXUSD"):
            self.assertEqual(team_for(symbol), "stable")
        for symbol in ("ENA", "SKY", "USUAL", "WLFI"):
            self.assertEqual(team_for(symbol), "defi")
        self.assertEqual(team_for("STABLE"), "payments")
        self.assertEqual(team_for("FRAX"), "other")

    def test_unknown_symbols_and_full_pairs_do_not_match_substrings(self):
        for symbol in ("", "  ", None, 42, "BTCUSDT", "DOGE/USDC", "DOGE2", "NEWUSD",
                       "MEMECOIN", "ſOL", "NEWCOIN", "PE PE"):
            with self.subTest(symbol=symbol):
                self.assertEqual(team_for(symbol), "other")
