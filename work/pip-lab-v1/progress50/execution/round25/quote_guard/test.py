"""Run under Python 3.12 -B -I -S. Invented timestamps only."""
from pathlib import Path
from runpy import run_path

check = run_path(str(Path(__file__).with_name("rule.py")))["check"]


def pair(buy=100.1, sale=112.1, review=160.1, end_buy=None, end_sale=None):
    return {"at": review, "buy": {"at": buy, "expires_at": end_buy},
            "sale": {"at": sale, "expires_at": end_sale}}


def verify(row, *expected):
    result = check(row)
    if result != expected:
        raise AssertionError((row, expected, result))
    return 1


def run():
    n = verify(pair())  # 12 and 60 inclusive
    n += verify(pair(100, 100, 100))
    n += verify(pair(100, 100, 160, 160.01, 161))
    n += verify(pair(100, 112.001, 112.001), "quote_spacing")
    n += verify(pair(100.01, 100, 120), "sale_before_buy")
    n += verify(pair(review=160.101), "buy_stale")
    n += verify(pair(100, 100, 160.01), "buy_stale", "sale_stale")
    n += verify(pair(100, 101, 100.99), "sale_future")
    n += verify(pair(101, 101, 100), "buy_future", "sale_future")
    n += verify(pair(end_buy=160.1), "buy_expired")
    n += verify(pair(end_sale=160.09), "sale_expired")
    n += verify(pair(end_buy=160.101, end_sale=160.101))
    n += verify(None, "review_time")
    n += verify({}, "review_time")
    invalid = [True, False, 0, -1, "101", [], {}, float("nan"), float("inf"), -float("inf")]
    for value in invalid + [None]:
        n += verify(pair(review=value), "review_time")
    for side in ("buy", "sale"):
        row = pair()
        del row[side]
        n += verify(row, side + "_missing")
        for missing in (None, [], "quote"):
            n += verify(pair() | {side: missing}, side + "_missing")
        for key, suffix in (("at", "_time"), ("expires_at", "_expiry")):
            row = pair()
            del row[side][key]
            n += verify(row, side + suffix)
            for value in invalid + ([None] if key == "at" else []):
                row = pair()
                row[side][key] = value
                n += verify(row, side + suffix)
    print(f"{n} timing checks passed")


if __name__ == "__main__":
    run()
