"""Compare the proposed deadline helper with the independent synthetic clock oracle."""
from itertools import product
from math import inf, nextafter
from pathlib import Path
import runpy
from types import SimpleNamespace as Record


def verify(proposal=None):
    if not __debug__:
        raise ValueError("Assertions required")
    here = Path(__file__).resolve().parent
    oracle = runpy.run_path(str(here / "expiry.py"))
    actual = runpy.run_path(str(proposal or here.parent / "data/reference_deadline.py"))
    ns = 10**9
    original = dict(selected=True, observed=990, migration=995, entry=1001, exit_at=1002,
                    first=(1000, 10*ns), final=(1004, 14*ns),
                    mint=(999, 9*ns, 0, 0), price=(998, 8*ns, 0, 0))
    tested = []

    def stamp(values):
        return Record(**dict(zip(("wall","tick_ns","age","date_age"), values))) if values else None

    def check(**change):
        case = original | change
        c = Record(mint="synthetic", pair="pool", migration_verified=True, quote_full=True,
                   observed_at=case["observed"], migration_at=case["migration"],
                   quote_at=case["entry"], exit_quote_at=case["exit_at"])
        proof = Record(mint_clock=stamp(case["mint"]), price_clock=stamp(case["price"]))
        now, tick = case["first"]
        bound = actual["capture_deadline"](c, proof, now=now, tick_ns=tick)
        now, tick = case["final"]
        result = actual["deadline_at"](bound, c, now=now, tick_ns=tick, previous=case.get("prior"))
        expected = oracle["deadline"](**case) or None
        assert result == expected, (change, result, expected)
        tested.append(result)
        return result

    assert check() == check(migration=999.5) == 1029
    assert check(migration=999.5, price=(998, 2*ns, 0, 0)) == 1029
    assert check(migration=925, mint=(999, 6*ns, 0, 0)) == 1012
    assert check(price=(998, 8*ns, 40, 0)) == 1018
    assert check(mint=(999, 9*ns, 3, 7.25)) == 1021.75
    assert check(mint=(999, 9*ns, 7, 3)) == 1022
    assert check(final=(1029,39*ns)) == 1029
    assert check(final=(1029,39*ns+1)) < 1029
    assert check(final=(1035,45*ns)) == 1029
    assert check(final=(1004,45*ns)) == 998
    for field, at, tick, age in (("mint",999,9,29), ("price",998,8,58)):
        assert check(**{field:(at,tick*ns,age,0)}, entry=1000, exit_at=1000,
                     final=(1000,10*ns)) == 1000
        assert check(**{field:(at,tick*ns,age,0)}, first=(1000,10*ns+1)) is None
    for field in ("observed","migration"):
        assert check(**{field:910}, entry=1000, exit_at=1000, final=(1000,10*ns)) == 1000
        assert check(**{field:nextafter(910., -inf)}) is None
    epoch = 1_800_000_000
    rounded = check(observed=epoch-10, migration=epoch-5, entry=epoch+1, exit_at=epoch+2,
                    mint=(epoch-1,9*ns,0,0), price=(epoch-2,8*ns,0,0),
                    first=(epoch,10*ns), final=(epoch+4,14*ns+1))
    assert rounded == nextafter(float(epoch+29), -inf)
    for key in ("observed","migration","mint","price","entry","exit_at"):
        assert check(**{key:None}) is None
    for update in (dict(price=(998,8*ns,False,1)), dict(mint=(999,9*ns,0)),
                   dict(price=(998,8*ns,0,-.1)), dict(mint=(999,9*ns,0,inf)),
                   dict(final=(1004,None)), dict(first=(1000,False)), dict(final=(1004,9*ns)),
                   dict(exit_at=1000),
                   dict(prior=(1001,11*ns,1029)), dict(prior=(1003,15*ns,1029)),
                   dict(prior=(1005,14*ns,1029)), dict(prior=(1003,13*ns,True))):
        assert check(**update) is None
    assert check(final=(1004,14*ns), prior=(1004,10*ns,1029)) == 1025
    assert check(final=(1010,18*ns), prior=(1004,17*ns,1026)) == 1026
    base = dict(mint="synthetic", pair="pool", observed_at=990, migration_at=995,
                migration_verified=True, quote_full=True, quote_at=1001, exit_quote_at=1002)
    proof = Record(mint_clock=stamp(original["mint"]), price_clock=stamp(original["price"]))
    capture = actual["capture_deadline"]
    assert capture(Record(**base), None, now=1000, tick_ns=10*ns) is None
    bound = capture(Record(**base), proof, now=1000, tick_ns=10*ns)
    assert bound is not None
    for change in (dict(mint="other"), dict(pair="other"), dict(observed_at=989),
                   dict(migration_at=996), dict(migration_verified=1), dict(quote_full=1)):
        assert actual["deadline_at"](bound, Record(**(base | change)), now=1004, tick_ns=14*ns) is None
    combinations = 0
    for a, b, dw, dt in product((1002,1004,1007), (10,12,17), (0,4,31), (0,4,31)):
        cap = check(final=(a,b*ns))
        final = check(final=(a+dw,(b+dt)*ns), prior=(a,b*ns,cap))
        assert final <= cap + min(0, dw-dt)
        combinations += 1
    return dict(comparisons=len(tested), invalid=tested.count(None), admission_rejections=7,
                drift_sequences=combinations,
                alternating_cap=1025, rounded=rounded)


if __name__ == "__main__":
    print(verify())
