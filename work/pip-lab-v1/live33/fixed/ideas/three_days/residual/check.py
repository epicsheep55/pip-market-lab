"""Reconcile free cash hourly from settled entry debits and exit credits only."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import accumulate, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[4] / "progress50/ideas/round59"
HOUR = timedelta(hours=1)
END = datetime.fromisoformat("2026-12-01T00:00Z")


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Unexpected input " + path.name)
    return data.decode("utf-8-sig").splitlines()


def check():
    if not __debug__:
        raise RuntimeError("Run without optimization")
    pinned(HERE.parent/"Plan.md", "4dc126ecdecdab615b4a9e5163c373cef9c7f21611de94b0ad870875bfed5334")
    accounts = list(csv.DictReader(pinned(ARCHIVE/"Accounts.csv",
        "b7fdef82dd4f5fae0d9d08c4c98c3e5af2f09daadea77a166509b78408210a74")))
    sales = list(csv.DictReader(pinned(ARCHIVE/"Sales.csv",
        "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f")))
    key = lambda r: (r["window"], r["feed"], r["micro"])
    expected = set(product(("full","restart"), ("kucoin","binance"), ("0","200")))
    assert len(accounts) == 8 and set(map(key, accounts)) == set(map(key, sales)) == expected
    out = []
    for acct in accounts:
        window, feed, micro = key(acct)
        start = datetime.fromisoformat(("2025" if window == "full" else "2026")+"-08-01T00:00Z")
        last = (END-start)//HOUR
        def hour(s):
            k, remainder = divmod(datetime.fromisoformat(s)-start, HOUR)
            assert not remainder and 0 <= k < last
            return k
        def stamp(k):
            return (start + HOUR*k).strftime("%Y-%m-%dT%H:%MZ")
        rows = [r for r in sales if key(r) == key(acct)]
        assert len(rows) == int(acct["sales"]) and not int(acct["missing"]) and not int(acct["unresolved"])
        # The balance jumps at integral hours only. A 72-hour shift preserves the
        # same partition, so hourly starts cover continuous time and the final edge.
        movements = [D(0)]*(last+1)
        realized = movements.copy()
        movements[0] = realized[0] = D(8)
        held = [None]*(last+1)
        previous = -1
        for r in rows:
            buy, sell = hour(r["entry"]), hour(r["exit"])
            assert previous < buy < sell
            debit, credit = D(r["debit"]), D(r["credit"])
            assert credit - debit == D(r["net"])
            movements[buy] -= debit
            movements[sell] += credit
            realized[sell] += credit-debit
            held[buy:sell] = [r]*(sell-buy)
            previous = sell
        free, booked = list(accumulate(movements)), list(accumulate(realized))
        debit_at = lambda k: D(held[k]["debit"]) if held[k] else D(0)
        assert all(free[k] + debit_at(k) == booked[k] for k in range(last+1))
        assert all(free[hour(r["exit"])] == D(r["settled"]) for r in rows)
        assert free[-1] == D(acct["remaining_cash"]) == D(acct["cash"]) and not D(acct["outstanding_debit"])
        starts = range(last-72+1)
        jump = lambda k: free[k+72]-free[k]
        gain = lambda k: booked[k+72]-booked[k]
        best = max(starts, key=jump)
        peak = free.index(max(free))
        rbest = max(starts, key=gain)
        assert jump(best) == gain(best) + debit_at(best) - debit_at(best+72)
        assert free[peak] < 11 and jump(best) < 3 and held[best] and not held[best+72]
        assert booked[72] == 8 and not held[0]
        if window == "full":
            assert not held[72] and hour(rows[0]["entry"]) == 73
        else:
            assert held[72]["symbol"] == "SOL" and hour(held[72]["entry"]) == 43
        if key(acct) == ("full","kucoin","0"):
            assert jump(73) == D(".611363353671") and gain(73) == D("-.008621093411")
        out.append(dict(window=window, feed=feed, micro=micro, peak_utc=stamp(peak), peak_free=free[peak],
                        first_end_utc=stamp(72), first_symbol=held[72]["symbol"] if held[72] else "",
                        first_debit=debit_at(72), first_free=free[72], best_start_utc=stamp(best),
                        best_end_utc=stamp(best+72), symbol=held[best]["symbol"], start_debit=debit_at(best),
                        end_debit=debit_at(best+72), free_increase=jump(best), earnings=gain(best),
                        best_realized_start_utc=stamp(rbest), best_realized_end_debit=debit_at(rbest+72)))
    return [{k: format(v,".12f") if isinstance(v,D) else v for k,v in row.items()} for row in out]


if __name__ == "__main__":
    records = check()
    with (HERE/"FreeCash.csv").open(encoding="utf8", newline="") as f:
        assert list(csv.DictReader(f)) == records
    print("PASS", len(records), "separate cases")
