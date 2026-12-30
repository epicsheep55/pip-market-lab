"""Integer nanosecond boundary controls only. No application imports."""
S = 10**9
MS = 10**6
GAP = 2125 * MS
METHODS = "ABBA" "BAAB" "ABBA"
TTL = dict(mint=30, price=60, dex=90, migration=90, observed=120,
           audit=600, macro=600, flow=120, sale=120, response=8, pair=12, quote=60)


def valid(kind, wall, tick, *, age=0, date=0):
    """Elapsed times and ages are relative to the applicable original evidence."""
    return min(age, date, wall, tick) >= 0 and max(age, date) + max(wall, tick) <= TTL[kind] * S


def formation(entry, exit_, end, batch_start=0):
    return (batch_start <= entry and exit_ - entry >= GAP and exit_ <= end
            and end - entry <= 12*S and end - batch_start < 20*S)


def three_slots(tail_ns=0, *, common=False, sale_age=3*S):
    # Both shared headers arrive at zero. First-ever use of three distinct assets.
    # The DEX and safety reports already exist; no stale record gets restamped.
    ages = dict(mint=16*S, price=0, dex=5*S, migration=3*S, observed=5*S,
                audit=4*S, macro=2*S, flow=S, sale=sale_age)
    assert ages["sale"] >= ages["flow"]
    starts = [3275*MS + i*GAP for i in range(6)]
    complete = [t+100*MS for t in starts[1::2]]
    complete[-1] += tail_ns
    failures = []
    for entry, exit_, finish in zip(starts[::2], starts[1::2], complete, strict=True):
        assert formation(entry, exit_, finish)
        assert valid("response", 0, finish-exit_) and valid("response", 0, 100*MS)
        review = complete[-1] if common else finish
        assert all(valid("quote", review-t, review-t) for t in (entry, exit_))
        failures.append([k for k, age in ages.items() if not valid(k, review, review, age=age)])
    return complete, failures


def run():
    for source, ttl in TTL.items():
        edge = ttl*S
        assert not valid(source, -1, 0)
        assert valid(source, edge, edge)
        assert not valid(source, edge+1, 0)
        assert not valid(source, 0, edge+1)
    assert valid("mint", 0, 14*S, age=15*S, date=16*S)
    assert not valid("mint", 0, 14*S+1, age=15*S, date=16*S)
    assert not valid("price", 0, 5*S+1, age=55*S, date=S)
    assert valid("mint", 0, 5*S+1)
    assert formation(10*S, 13*S, 20*S-1) and not formation(10*S, 13*S, 20*S)
    assert formation(0, GAP, 12*S) and not formation(0, GAP, 12*S+1)
    assert not formation(0, GAP-1, 12*S)
    assert valid("response", 0, S, age=7*S) and not valid("response", 0, S+1, age=7*S)
    exact, good = three_slots()
    assert exact == [5500*MS, 9750*MS, 14000*MS] and good == [[], [], []]
    late, immediate = three_slots(1)
    _, common = three_slots(1, common=True)
    _, sale = three_slots(sale_age=111*S)
    assert late[-1] == 14*S+1 and immediate == [[], [], ["mint"]]
    assert common == [["mint"]]*3 and sale == [[], ["sale"], ["sale"]]
    positions = {m: [i for i, x in enumerate(METHODS, 1) if x == m] for m in "AB"}
    assert all(len(p)==6 and sum(p)==39 for p in positions.values())
    second = {m: sum(i*i for i in p) for m,p in positions.items()}
    assert second == {"A":327, "B":323}
    return dict(edges=len(TTL), finish_ns=exact, late_ns=late[-1],
                immediate=immediate, common=common, older_sale=sale, position_squares=second)
