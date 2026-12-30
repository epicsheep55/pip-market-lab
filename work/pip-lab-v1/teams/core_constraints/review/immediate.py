"""Supplement only. Imports the reviewer's own independent prior arithmetic."""
from hashlib import sha256
import json
import sys
from check import Fees, HERE, PEAKS, Q, U, available, ceil


def confirm_original():
    for line in (HERE/"SHA256SUMS").read_text().splitlines():
        expected, path = line.split("  ")
        assert sha256((HERE/path).read_bytes()).hexdigest() == expected


def threshold(fees, first, k):
    b = first["working_cash"]
    seed = first["ticket"]
    growth = 8*U+1
    loss_room = 1-Q(7,10)*k
    h = (b+growth)//loss_room+1
    grid = k.denominator
    integer_mark_h = ceil(Q(h, grid))*grid
    assert loss_room*(h-1) <= b+growth < loss_room*h
    assert loss_room*(integer_mark_h-grid) <= b+growth < loss_room*integer_mark_h
    assert (integer_mark_h*k).denominator == 1
    success = fees.order(b)
    assert success["pnl"] == 2*seed and success["debit"] == b
    assert fees.order(b-1)["pnl"] == 2*seed-1
    tests = []
    for amount in sorted({h,integer_mark_h}):
        lock = amount-b-growth
        trigger = Q(7,10)*k*amount
        margin = lock-trigger
        # This proves there is no room for one extra micro of G or B.
        assert 0 < margin <= 1
        assert amount-growth-b == lock and 0 < growth < amount
        settled = amount-growth+success["pnl"]
        assert settled == lock+success["net"] and settled > amount
        unrestricted = available(settled,lock,b,success["pnl"],0,0)
        raised = available(settled,lock+1,b,success["pnl"],0,0,lock_added=1)
        assert unrestricted//2 == seed and raised//2 == seed-1
        assert fees.order(unrestricted//2)["state"] == "sold"
        assert fees.order(raised//2)["state"] == "no_entry"
        # If the minimum failed immediately, no further funding is inferred.
        updated_peak = max(k*amount,settled)
        assert settled-seed > Q(7,10)*updated_peak
        assert available(settled-seed,lock,b,unrestricted,unrestricted,unrestricted)==0
        tests.append(dict(h=amount, growth=growth, operating=b, cash_floor=lock,
            margin=str(margin), successful_settlement=settled, new_high_gain=settled-amount,
            updated_peak=str(updated_peak), eligible=unrestricted,
            minimum_seed=seed, eligible_with_one_micro_locked=raised,
            seed_cap_with_one_micro_locked=raised//2, cash_after_lost_seed=settled-seed))
    return dict(k=str(k), min_h=h, min_h_integer_mark=integer_mark_h, tests=tests)


def controls(fees, k):
    b, lock = 180*U, 720*U
    h, g = 1000*U, 100*U
    trigger = Q(7,10)*k*h
    assert h-g == b+lock > trigger
    unknown = fees.order(b,None)
    cash = h-g-unknown["debit"]
    assert cash == lock
    assert all(unknown[field] is None for field in ["mark","net","sell_fee","pnl"])
    assert available(None,lock,b,0,0,0) == 0
    assert (cash > trigger) == (k == 1)
    idle = h-g
    old = fees.order(b)["pnl"]
    flat = fees.order(b,Q(1))["pnl"]
    assert flat < 0 < old and idle+flat > trigger and idle+old < h
    assert available(idle,lock,b,0,0,0) == 0
    assert available(idle+old,lock,b,old,old,old) == 0
    assert available(idle+flat,lock,b,flat,0,0) == 0
    return dict(k=str(k), barrier=int(trigger), missing_fresh_sale=unknown,
                cash_with_sale_missing=cash, equity_with_sale_missing=None,
                halt_given_nonnegative_unlevered_position=False if cash > trigger else None,
                idle_cash=idle, stale_cash=idle+old, flat_cash=idle+flat,
                restart_capacity_all_controls=0)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise SystemExit("Run Python 3.12 with assertions enabled")
    confirm_original()
    results = {"currency_unit":"one millionth of a nominal dollar"}
    for name,fees in [("base",Fees(500,0)),("stress",Fees(200,50000))]:
        first = fees.inverse()
        results[name] = dict(boundaries=[threshold(fees,first,k) for k in PEAKS],
                             controls=[controls(fees,k) for k in PEAKS])
    out = (json.dumps(results,indent=2,sort_keys=True)+"\n").encode()
    write = sys.argv[1:] == ["--write"]
    if write:
        (HERE/"immediate.json").write_bytes(out)
    assert (HERE/"immediate.json").read_bytes()==out
    files = ["SHA256SUMS","Immediate-scope.md","immediate.py","immediate.json","Immediate.md"]
    receipt = "".join(sha256((HERE/path).read_bytes()).hexdigest()+"  "+path+"\n"
                      for path in files).encode()
    if write:
        (HERE/"Immediate.sha256").write_bytes(receipt)
    assert (HERE/"Immediate.sha256").read_bytes()==receipt
    confirm_original()
    print("Passed 4 immediate minima, 6 admissible peak cases and 4 missing-sale controls.")
