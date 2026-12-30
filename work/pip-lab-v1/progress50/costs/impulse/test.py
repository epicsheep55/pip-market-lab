from decimal import Decimal as D

from rule import choose


def check():
    symbols = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
    flat = (200.0,) * 168
    rise = tuple(float(i) for i in range(33, 201))
    fall = rise[::-1]
    cases = (
        ("no original", None, rise, None),
        ("flat", "BTC", flat, None),
        ("rise", "BNB", rise, "BNB"),
        ("fall", "SOL", fall, None),
        ("weak rise", "ETH", flat[:-1] + (200.99,), None),
        ("exactly 50 bp", "XRP", flat[:-1] + (201.0,), None),
        ("above 50 bp", "TAO", flat[:-1] + (201.01,), "TAO"),
        ("six intervals", "ZEC", flat[:-7] + (198.0,) + flat[-6:], "ZEC"),
        ("no replacement", "SOL", flat, None),
    )
    for label, original, path, expected in cases:
        other = rise if label in ("no original", "no replacement") else flat
        history = {s: path if s == original else other for s in symbols}
        assert all(len(prices) == 168 for prices in history.values())
        assert choose(history, original) == expected, label

    # Solve for the reference sale price from a $1 reference purchase.
    principal, fee, fixed = D("0.42"), D("0.001"), D("0.0002")
    quantity = principal / (1 + fee)
    debit = principal * (1 + fee) + fixed
    exit_reference = (debit + fixed) / (quantity * (1 - fee) ** 2)
    assert round((exit_reference - 1) * 10000, 4) == D("49.6325")
    print(f"{len(cases)} synthetic decisions and 1 cost check passed")


if __name__ == "__main__":
    check()
