"""Synthetic fixed plurality winners only. All amounts in millionths of a dollar."""

START = 8_000_000
LIMIT = 620_000
MINIMUM = 420_000
TICK = 100
WEEKS = 50


def sale_credit(raw):
    # A single invented whole unit. Adverse move, tick down, 0.1% sale fee.
    sale = (raw * 999 // (1000 * TICK)) * TICK
    assert sale % 1000 == 0
    return sale * 999 // 1000


def replay(a_exit):
    # Each nonblank six-hour review already has a unique plurality winner.
    votes = {0: "A", 48: "B", 96: "A", 162: "A"}
    raw_entry = 599_400
    principal = ((raw_entry * 1001 + 1000 * TICK - 1) // (1000 * TICK)) * TICK
    debit = principal * 1001 // 1000
    assert MINIMUM <= principal == 600_000 and debit == 600_600
    assert debit <= LIMIT < 2 * MINIMUM
    cash = START
    settled_at = -1
    bought = []
    denied = []
    late = []
    for decision in range(0, WEEKS * 168, 6):
        coin = votes.get(decision % 168)
        if coin is None:
            continue
        t = decision + 1
        assert decision > settled_at
        if t + 24 >= WEEKS * 168:
            late.append((t, coin))
            continue
        used = sum(cost for hour, name, cost, _ in bought
                   if t - 168 < hour < t and name == coin)
        if LIMIT - used < MINIMUM:
            denied.append((t, coin))
            continue
        # Identical hypothetical prior close and buy open. No stop, no extra fee.
        assert debit <= min(LIMIT - used, cash // 10)
        raw_exit = a_exit if coin == "A" else 595_600
        assert raw_exit > principal * 85 // 100
        net = sale_credit(raw_exit) - debit
        bought.append((t, coin, debit, net))
        settled_at = t + 24
        cash += net
    assert len(bought) == 100 and len(denied) == 99
    assert late == [(WEEKS * 168 - 5, "A")]
    for week in range(WEEKS):
        assert [row[:2] for row in bought[2*week:2*week+2]] == [
            (week*168 + 1, "A"), (week*168 + 49, "B")]
        expected = [(week*168 + 97, "A")]
        if week + 1 < WEEKS:
            expected.append((week*168 + 163, "A"))
        assert denied[2*week:2*week+2] == expected
    return cash, bought


cash, first = replay(610_700)
other, second = replay(605_700)
assert [row[:3] for row in first] == [row[:3] for row in second]
totals = {coin: sum(net for _, name, _, net in first if name == coin)
          for coin in ("A", "B")}
assert totals == {"A": 439_500, "B": -309_750}
no_best = cash - max(row[3] for row in first)
no_a = cash - totals["A"]
assert (cash, no_best, no_a, other) == (8_129_750, 8_120_960, 7_690_250, 7_880_000)
print("100 sales per path, identical entries, 50 per coin, 99 cap denials, one late")
print("Net by coin (microdollars)", totals)
print("Ending, no best, no A, changed A exits (microdollars)", cash, no_best, no_a, other)
