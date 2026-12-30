from itertools import product
from math import nextafter, inf

from rule import choose


def run():
    tickers = "BNB BTC ETH SOL TAO XRP ZEC".split()
    rise = tuple(float(i + 1) for i in range(168))
    count = 0

    def check(prices, expected, original="TAO"):
        nonlocal count
        history = dict.fromkeys(tickers, rise)
        history["TAO"] = prices
        actual = choose(history, original)
        if actual != expected:
            raise AssertionError((count + 1, actual, expected))
        count += 1

    check(rise, None, None)
    check((1.0,) * 168, None)
    check(rise, "TAO")
    check(rise[::-1], None)
    check((1.0,) * 167 + (2.0,), None)

    # Use forward indices so an off-by-one error samples an unrelated close.
    for steps in product((-1, 0, 1), repeat=4):
        prices = [0.5] * 168
        prices[0] = 10.0
        level = prices[0]
        for index, step in zip((95, 143, 161, 167), steps):
            level += step
            prices[index] = level
        check(tuple(prices), "TAO" if steps == (1, 1, 1, 1) else None)

    prices = list(rise)
    prices[-1] = nextafter(prices[161], inf)
    check(tuple(prices), "TAO")
    print(f"{count} synthetic cases passed")


if __name__ == "__main__":
    run()
