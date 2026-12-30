"""Synthetic challenges for the fixed par-only, 500,000 micro-USDC comparison."""


def check(assess, sample):
    count = 0

    def fixture():
        packet = sample()
        assert packet["par"] is True
        assert packet["terms"]["principal"] == 500_000
        packet["terms"]["sale_minimum"] = 515_000
        return packet

    def unresolved(packet, label):
        nonlocal count
        result = assess(packet)
        assert result["status"] == "unresolved" and result["figures"] is None, label
        count += 1

    for par in (False, None, 1, 1.0, 0.99, 1.01, "true", {"usdc": 1}):
        packet = fixture()
        packet["par"] = par
        unresolved(packet, ("par", par))
    packet = fixture()
    del packet["par"]
    unresolved(packet, "missing par assumption")

    for principal in (499_999, 500_001, 0, 1, 500_000.0, 500_000.5, "500000", True, False, None):
        packet = fixture()
        packet["terms"]["principal"] = principal
        unresolved(packet, ("principal", principal))
    packet = fixture()
    del packet["terms"]["principal"]
    unresolved(packet, "missing principal")

    for key in ("decimals", "principal_decimals"):
        for location in ("packet", "terms"):
            packet = fixture()
            target = packet if location == "packet" else packet["terms"]
            target[key] = 6
            unresolved(packet, (location, key))

    # Both deposits fit. Even at the 620,000 cap, the recovery denominator
    # stays at 500,000. The two 20,000 charges already reduce the numerator.
    for rent in (0, 100_000):
        for delta, status in ((-1, "outside"), (0, "within"), (1, "within")):
            packet = fixture()
            minimum = 20_000 + 20_000 + 475_000 + delta
            packet["terms"].update(rent=rent, sale_minimum=minimum)
            result = assess(packet)
            assert result["status"] == status, (rent, minimum, result)
            recovery = result["figures"]["net_recovery"]
            assert recovery == 475_000 + delta
            assert (20 * recovery >= 19 * 500_000) == (status == "within")
            assert 20 * recovery < 19 * (500_000 + 20_000 + 20_000)
            count += 1
    return count
