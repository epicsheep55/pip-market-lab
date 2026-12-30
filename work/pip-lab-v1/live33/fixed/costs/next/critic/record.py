"""Synthetic record controls. A timely equal price alone cannot prove a paste."""

from copy import deepcopy


def tests(evaluate, fixture) -> int:
    base = fixture()
    pair, sale = base["pair"], base["sale"]
    if (sale["minimum"] != 551_269 or sale["units"] != pair["buy_min"]
            or sale["at"] != base["due_at"] or base["target"] != 754_475
            or base["bridge"] != 0 or pair["sell_min"] != 515_000):
        raise AssertionError("synthetic terms changed")
    calls = 0

    def case(expect=None, **changes):
        nonlocal calls
        row = deepcopy(base)
        for path, value in changes.items():
            key, _, sub = path.partition("__")
            if sub:
                if value is missing:
                    del row[key][sub]
                else:
                    row[key][sub] = value
            elif value is missing:
                del row[key]
            else:
                row[key] = value
        calls += 1
        try:
            output = evaluate(row)
        except ValueError:
            if expect is None:
                return
            raise
        if expect is None:
            raise AssertionError(("invalid packet accepted", tuple(changes)))
        if (output["state"] != expect or output["live_authority"] is not False
                or type(output["verified_trades"]) is not int or output["verified_trades"] != 0):
            raise AssertionError(("incorrect state or authority", calls))
        if expect == "held":
            assert output["ledger"] is output["after_entry"] is output["comparison"] is None
            return
        first = output["after_entry"]
        assert first["remaining_usdc"] == 6_900_000 and first["remaining_native"] == 9_195_525
        assert first["locked"] == output["ledger"]["locked"] == 754_475
        if expect == "open":
            assert output["ledger"] == first and output["comparison"] is None
        else:
            after = output["ledger"]
            assert after["remaining_usdc"] == 6_900_000 + row["sale"]["minimum"]
            assert after["remaining_native"] == 9_145_525
            assert output["comparison"]["versus_eight"] == (
                "1/2" if row["sale"]["minimum"] == 551_269 else "-1/2")

    missing = object()
    case("closed")
    case("closed", sale__quoted=555_433, sale__minimum=551_268)
    case("open", sale=None)
    case("held", gas=30_000, sale=None)
    # The lower 75 bp guarantee is consistent, yet misses the reference by one.
    case("held", pair__sell_out=518_890, pair__sell_min=514_999, sale=None)
    case(pair__sell_out=518_890, pair__sell_min=514_999)
    case(gas=30_000)

    case(review_at=base["entry_at"] + 61)
    case(reverse_at=base["entry_at"] + 13, review_at=base["entry_at"] + 13)
    case(review_at=base["reverse_at"] - 1)
    case(review_rate="1.00000000000001")
    case(sale__at=base["due_at"] - 1)
    case(sale__at=base["due_at"] + 1)
    case(sale__at=base["reverse_at"], sale__quoted=pair["sell_out"],
         sale__minimum=pair["sell_min"], sale__spot=base["spot"])
    case(sale=pair.copy())
    case(pair__sell_in=pair["buy_out"])
    case(sale__units=pair["buy_out"])
    case(sale__units=pair["buy_min"] - 1)
    case(sale__minimum=sale["minimum"] + 1)
    case(target=None)
    case(bridge=missing)
    case(extra=missing)
    case(extra=1)
    case(sale__extra=None)
    case(sale__extra=1)
    case(sale__sol=missing)
    case(sale__rate=missing)
    case(sale__refund=base["target"])
    case(refund=base["target"])
    return calls
