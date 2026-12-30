"""First-book-only bounds, with hypothetical prices kept distinct from receipts."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
FREEZE = "ea43fcf4ada7c4466c0aa9fdbb1db9fb4cd555e3fa1dfbdd949d4eed1099c7ae"


def _read(name, digest):
    raw = (ROOT / name).read_bytes()
    assert sha256(raw).hexdigest() == digest
    return json.loads(raw)


def _fmt(x, n):
    scaled = x * 10**n
    assert scaled == int(scaled)
    return ("-" if scaled < 0 else "") + f"{abs(int(scaled)) // 10**n}.{abs(int(scaled)) % 10**n:0{n}d}"


def check():
    freeze = _read("EntryFreeze.json", FREEZE)
    first = _read("FirstBook.json", freeze["first_sha256"])
    entries = _read("Entries.json", freeze["entries_sha256"])
    assert first["finished_ns"] <= freeze["frozen_ns"] and first["visit"] == "First"
    book = {b["market"]: b["point"] for b in first["books"]}
    rows, blocked = [], 0
    for plan in entries["plans"]:
        bps = plan["fee_bps"]
        net = F(10000-bps, 10000)
        for entry in plan["entries"]:
            market = entry["market"]
            point = book[market]
            q, step = F(entry["quantity"]), F(entry["step"])
            if not q:
                assert plan["capital_usd"] == 8 and entry["entry_cost"] is None
                blocked += 1
                continue
            assert plan["capital_usd"] == 40000 and q % step == 0
            places = first["rules"][market]["counter_decimals"]
            tick, debit, minimum = F(1, 10**places), F(entry["entry_cost"]), F(entry["minimum"])
            assert debit * 100 == ceil(100 * q * F(point["ask"]) * (2-net))
            target = max(debit/net, minimum)
            bid = ceil(target / (q * tick)) * tick
            credit = lambda gross: F(floor(100 * gross * net), 100)
            assert credit(q * bid) >= debit > credit(q * (bid - tick))
            best = F(point["bid"])
            top = min(q, (F(point["bid_size"]) // step) * step)
            limit = ceil(F(99, 100) * best / tick) * tick
            stress_gross = top * best + (q - top) * limit
            assert minimum <= stress_gross <= best * q
            assert 100 * limit >= 99 * best and 100 * stress_gross >= 99 * best * q
            assert credit(stress_gross) <= credit(best * q) < debit
            # A best bid at the necessary threshold with just one increment
            # displayed still fails if the other units trade near the 1% cap.
            floor_bid = ceil(F(99, 100) * bid / tick) * tick
            mixed = step * bid + (q-step) * floor_bid
            assert 100 * mixed >= 99 * bid * q and credit(mixed) < debit
            rows.append(dict(market=market, allocation_pct=plan["allocation_pct"], fee_bps=bps,
                quantity=entry["quantity"], debit=entry["entry_cost"], gross_exact=str(target),
                gross_ceil_usd_6dp=_fmt(F(ceil(10**6 * target), 10**6), 6),
                minimum_uniform_bid=_fmt(bid, places), first_bid=point["bid"],
                unchanged_full_bid_pnl=_fmt(credit(q*best)-debit, 2),
                hypothetical_second_level=q > top, lowest_in_band=_fmt(limit, places),
                unchanged_sweep_pnl=_fmt(credit(stress_gross)-debit, 2),
                at_threshold_thin_top_pnl=_fmt(credit(mixed)-debit, 2)))
    assert len(rows) == blocked == 12
    return dict(research_only=True, orders=0, observed_exits_used=0, no_entry=blocked,
                freeze_sha256=FREEZE, bounds=rows)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
