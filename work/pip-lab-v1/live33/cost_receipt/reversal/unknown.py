"""Invented witnesses to what one monetary projection leaves unknown.

Fix a hypothetical sale at its minimum, at par. Immediate cash change is
back - principal - total charges - newly locked deposit. Even this stronger
assumption leaves charges, deposits and the simultaneous bid-ask spread
undetermined. No fill, fee or deposit is attributed to a real record.
"""


def tests() -> int:
    row = dict(principal=500_000, tokens=10, back=540_000, gas=20_000,
               rate=None, fee_pct=None, slippage_pct=None, impact_ok=True)
    room = row["back"] - row["principal"]
    assert room - 2 * row["gas"] == 0  # Estimate only.

    def cash(charges, locked):
        return room - charges - locked

    # Same estimated gas. One microdollar on either side reverses the sign.
    assert cash(room - 1, 0) == 1
    assert cash(room + 1, 0) == -1
    # Locking two units has the same immediate effect as two extra charges.
    # The locked amount is separate and its later release is unknown.
    assert cash(room - 1, 2) == cash(room + 1, 0)
    assert cash(room - 1, 2) + 2 == 1  # Conditional full release.

    # Even granting the entire lot a known exit bid, the simultaneous
    # ask is missing. The earlier purchase is at a different time.
    bid = 54_000
    assert bid * row["tokens"] == row["back"]
    assert [ask - bid for ask in (54_001, 54_003)] == [1, 3]
    return 7
