import unittest

from rule import choose


ASSETS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
ORIGINAL = "SOL"
PEERS = tuple(asset for asset in ASSETS if asset != ORIGINAL)
RISE = tuple(float(hour + 1) for hour in range(168))
FALL = RISE[::-1]
FLAT = (100.0,) * 168


def market(series):
    return dict.fromkeys(ASSETS, series)


def daily(winners, candidate=RISE):
    prices = market(FLAT)
    prices[ORIGINAL] = candidate
    for peer in PEERS:
        closes = [100.0] * 168
        for hour, group in zip((119, 143, 167), winners, strict=True):
            closes[hour] = closes[hour - 24] + (peer in group)
        prices[peer] = tuple(closes)
    return prices


class BreadthTests(unittest.TestCase):
    def test_no_nomination(self):
        self.assertIsNone(choose(market(RISE), None))

    def test_flat(self):
        self.assertIsNone(choose(market(FLAT), ORIGINAL))

    def test_rise(self):
        self.assertEqual(choose(market(RISE), ORIGINAL), ORIGINAL)

    def test_fall(self):
        self.assertIsNone(choose(market(FALL), ORIGINAL))

    def test_flat_candidate(self):
        self.assertIsNone(choose(daily([PEERS] * 3, FLAT), ORIGINAL))

    def test_falling_candidate(self):
        self.assertIsNone(choose(daily([PEERS] * 3, FALL), ORIGINAL))

    def test_four_peers_each_day(self):
        self.assertEqual(choose(daily([PEERS[:4]] * 3), ORIGINAL), ORIGINAL)

    def test_only_three_on_first_day(self):
        self.assertIsNone(choose(daily([PEERS[:3], PEERS, PEERS]), ORIGINAL))

    def test_only_three_on_second_day(self):
        self.assertIsNone(choose(daily([PEERS, PEERS[:3], PEERS]), ORIGINAL))

    def test_only_three_on_last_day(self):
        self.assertIsNone(choose(daily([PEERS, PEERS, PEERS[:3]]), ORIGINAL))

    def test_rotating_four_no_common_winner(self):
        winners = [PEERS[:4], PEERS[2:], PEERS[:2] + PEERS[4:]]
        self.assertEqual(choose(daily(winners), ORIGINAL), ORIGINAL)

    def test_net_gain_with_daily_declines(self):
        candidate = list(FLAT)
        candidate[95], candidate[119], candidate[143], candidate[167] = 90., 110., 105., 95.
        self.assertEqual(choose(daily([PEERS] * 3, tuple(candidate)), ORIGINAL), ORIGINAL)


if __name__ == "__main__":
    unittest.main()
