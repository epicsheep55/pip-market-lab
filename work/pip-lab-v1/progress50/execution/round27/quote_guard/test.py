"""Deterministic source and freshness tests. No clock or downloads."""
from pathlib import Path
from runpy import run_path

check = run_path(str(Path(__file__).with_name("rule.py")))["check"]
REVIEW = 1_700_000_100.1


def verify(x, review, *expected):
    result = check(x, review)
    if result != expected:
        raise AssertionError((x, review, expected, result))
    return 1


def sample():
    return {
        "screen": {
            "at": 1700000060, "migration_at": 1700000010.1,
            "buy": {"at": 1700000040.1, "expires_at": None},
            "sale": {"at": 1700000052.1, "expires_at": 1700000100.101},
        },
        "receipts": {
            "buy": {"requested_at": 1700000040.1, "received_at": 1700000052.1},
            "sale": {"requested_at": 1700000052.1, "received_at": 1700000060},
        },
    }


def changed(path, value):
    x = sample()
    obj = x
    *parts, key = path.split(".")
    for part in parts:
        obj = obj[part]
    if value is ...:
        del obj[key]
    else:
        obj[key] = value
    return x


def run():
    x = sample()
    n = verify(x, 1700000060)
    n += verify(x, REVIEW)  # 90s, 60s, 12s and receipt equality all pass
    n += verify(x, 1700000100.101, "migration_age", "buy_age", "sale_expired")
    n += verify(x, 1700000112.101, "migration_age", "buy_age", "sale_age", "sale_expired")
    n += verify(x, 1700000059, "screen_time")
    n += verify(changed("screen.migration_at", 1700000060.1), REVIEW, "migration_time")
    n += verify(changed("screen.migration_at", 1700000010.099), REVIEW, "migration_age")
    n += verify(changed("receipts.buy.received_at", 1700000052.101), REVIEW,
                "sale_before_buy_receipt")
    y = changed("screen.sale.at", 1700000052.101)
    y["receipts"]["sale"]["requested_at"] = 1700000052.101
    n += verify(y, REVIEW, "quote_spacing")
    y = changed("screen.sale.at", 1700000040)
    y["receipts"]["sale"]["requested_at"] = 1700000040
    n += verify(y, REVIEW, "sale_age", "quote_spacing", "sale_before_buy_receipt")
    n += verify(y, 1700000060, "quote_spacing", "sale_before_buy_receipt")
    y = sample()
    for side in ("buy", "sale"):
        y["screen"][side]["at"] = 1700000060
        y["receipts"][side] = dict(requested_at=1700000060, received_at=1700000060)
    n += verify(y, 1700000060)
    y = sample()
    for side in ("buy", "sale"):
        y["screen"][side] = y["receipts"][side] = None
    n += verify(y, 1700000200, "migration_age", "buy_missing", "sale_missing")
    invalid = [True, 0, -1, "1700000060", [], {}, float("inf"), float("nan"), None]
    for value in invalid:
        n += verify(x, value, "review_time")
    for value in invalid + [...]:
        n += verify(changed("screen.at", value), REVIEW, "screen_time")
        n += verify(changed("screen.migration_at", value), REVIEW, "migration_time")
    for side in ("buy", "sale"):
        q, r = "screen." + side, "receipts." + side
        n += verify(changed(q, None), REVIEW, side + "_missing", side + "_orphan_receipt")
        n += verify(changed(r, None), REVIEW, side + "_receipt_missing")
        n += verify(changed(q + ".expires_at", REVIEW), REVIEW, side + "_expired")
        n += verify(changed(q + ".expires_at", None), REVIEW)
        n += verify(changed(r + ".requested_at", 1700000040), REVIEW, side + "_request_time")
        for arrival in (1700000039, 1700000060.001):
            n += verify(changed(r + ".received_at", arrival), REVIEW, side + "_receipt_time")
        for value in invalid + [...]:
            n += verify(changed(q + ".at", value), REVIEW, side + "_time", side + "_request_time")
            n += verify(changed(r + ".requested_at", value), REVIEW, side + "_request_time")
            n += verify(changed(r + ".received_at", value), REVIEW, side + "_receipt_time")
            if value is not None:
                n += verify(changed(q + ".expires_at", value), REVIEW, side + "_expiry")
    print(f"{n} synthetic timing checks passed")


if __name__ == "__main__":
    run()
