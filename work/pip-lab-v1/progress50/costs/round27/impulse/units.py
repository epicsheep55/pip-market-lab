"""Synthetic delayed refunds. All accepted amounts are integer millionths."""
from decimal import Decimal


def challenge(adapt, sample):
    """Count complete input cases, including rejection of noninteger money."""
    count = 0
    prior = None
    for amount in (1, 10_000, 10_347, 10_348, 117_998, 117_999):
        packet = sample()
        buy, _, refund = packet["events"]
        deposit = buy["rent"]
        assert deposit == 117_999
        refund["amount"] = amount
        result = adapt(packet)
        envelope = result["envelope"]
        assert envelope is not None, ("missing refund evidence", amount)
        [row] = envelope["case"]["rows"]
        [supplement] = envelope["refunds"]
        after = row["after"]
        cash, reserved, returned, net = (result[k] for k in ("cash", "reserved", "returned", "net"))
        recorded = supplement["amount"]
        assert all(type(n) is int for n in (after, cash, reserved, returned, net, recorded))
        assert recorded == returned == amount
        assert cash == after + amount
        assert reserved == deposit - amount
        assert result["held"] is (reserved > 0)
        assert cash + reserved == row["before"] + net
        if prior is not None:
            old_amount, old_after, old_cash, old_reserved, old_net = prior
            assert (after, net) == (old_after, old_net)
            assert cash - old_cash == old_reserved - reserved == amount - old_amount
        prior = amount, after, cash, reserved, net
        count += 1

    malformed = (
        Decimal("0.01"), Decimal("10000"), 0.01, 10_000.0,
        "0.01", "0.010000", "0.000001", "1", "10000", "10000.0", "1e4",
    )
    for amount in malformed:
        packet = sample()
        packet["events"][2]["amount"] = amount
        try:
            result = adapt(packet)
        except ValueError:
            pass
        else:
            assert result["held"] and result["envelope"] is None, ("coerced refund", repr(amount))
        count += 1
    return count
