from rule import choose


def series(start, end):
    return (float(start),) * 144 + tuple(
        start + (end - start) * hour / 24 for hour in range(1, 25)
    )


# Each case sets the original's prices, five common peers, and one final peer.
cases = [
    ("absent", None, (200, 204), (100, 100), (100, 100), None),
    ("flat", "BTC", (200, 200), (100, 100), (100, 100), None),
    ("rise", "BTC", (200, 204), (100, 101), (100, 101), "BTC"),
    ("fall despite lead", "BTC", (200, 198), (100, 98), (100, 98), None),
    ("equal leaders", "BTC", (200, 204), (100, 101), (100, 102), None),
    ("exact 0.5 point", "BTC", (200, 204), (100, 101), (1000, 1015), None),
    ("only 0.4 point", "BTC", (200, 204), (100, 101), (1000, 1016), None),
    ("clear by 0.6 point", "BTC", (200, 204), (100, 101), (1000, 1014), "BTC"),
    ("no substitution", "BTC", (200, 204), (100, 101), (100, 103), None),
    ("zero despite lead", "BTC", (200, 200), (100, 99), (100, 99), None),
    ("small gain beats losses", "BTC", (1000, 1001), (100, 99), (100, 99), "BTC"),
]

for label, original, prices, others, final, expected in cases:
    history = {key: series(*others) for key in "BNB BTC ETH SOL TAO XRP ZEC".split()}
    history["BTC"] = series(*prices)
    history["ZEC"] = series(*final)
    actual = choose(history, original)
    assert actual == expected, (label, actual, expected)
print(f"{len(cases)} synthetic cases passed")
