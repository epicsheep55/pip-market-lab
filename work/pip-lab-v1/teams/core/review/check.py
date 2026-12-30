"""Independent read-only audit. Raw ZIPs and outputs only, no engine imports."""
import csv
from collections import Counter, defaultdict
from datetime import datetime, UTC
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import io
import json
from math import isqrt
from pathlib import Path
import zipfile

BASE = Path(__file__).resolve().parents[1]
U = 1_000_000
Q = 10**10  # 8 decimals in price and quantity, 6 in cash
W = 168
ETH = "ETHUSDT"


def read(name):
    return json.loads((BASE / name).read_bytes())


def hour(iso):
    return int(datetime.fromisoformat(iso).replace(tzinfo=UTC).timestamp()) // 3600


def raw():
    meta = read("data/manifest.json")
    path = BASE / "data" / meta["archive_relative_to_manifest"]
    opens, closes = defaultdict(dict), defaultdict(dict)
    for name, digest in meta["sha256"].items():
        archive = (path / name).read_bytes()
        assert sha256(archive).hexdigest() == digest
        symbol = name.split("-")[0]
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            for fields in csv.reader(z.read(name[:-4] + ".csv").decode("ascii").splitlines()):
                i = int(fields[0][:10]) // 3600
                assert i not in opens[symbol]
                opens[symbol][i] = int(Decimal(fields[1]) * 10**8)
                closes[symbol][i] = int(Decimal(fields[4]) * 10**8)
    assert sum(map(len, opens.values())) == 109_584
    return opens, closes


def fee(gross):
    return (gross + 499) // 500


def winner(closes, decision):
    scores = {s: Fraction(c[decision-1], c[decision-1-W])
              for s, c in sorted(closes.items()) if s != ETH}
    return max(scores, key=scores.get) if max(scores.values()) > 1 else None


def scheduled(closes, entry, price):
    return min([entry + 120] + [i + 2 for i in range(entry, entry+120)
                                if closes[i] * 100 <= price * 85])


def shadow(opens, closes, decision):
    sym = winner(closes, decision)
    if sym is None:
        return 0
    entry = decision + 1
    price = opens[sym][entry]
    n = (8*U*500 // 501) * Q // price
    cost = (n*price + Q-1) // Q
    sale = n * opens[sym][scheduled(closes[sym], entry, price)] // Q
    assert sale >= 5*U
    return sale - fee(sale) - cost - fee(cost)


def trace_check(row, events, opens, closes):
    initial, key = row["start"], row["policy"]
    threshold = 8*U if key.startswith("early") else 16*U if key.startswith("delay") else 0
    tradable = key.endswith("_traded")
    def cap(equity):
        return min(equity, isqrt(equity * threshold)) if threshold else equity
    g = 0 if key == "cash" else cap(initial)
    assert row["initial_growth"] == g
    principal = core = (initial-g)//4 if tradable else 0
    sealed, held = initial-g-core, 0
    peak, worst, fees, gpeak, swept = initial, 0, 0, g, 0
    net, high, since, spent, failed = 0, 0, 0, 0, None
    positions, by_time = {}, defaultdict(list)
    for e in events:
        by_time[hour(e["time"])].append(e)
    halfway = hour("2025-08-01")
    equity = initial
    for i in range(hour("2024-08-01"), hour("2026-08-01")):
        if i == halfway:
            assert equity == row["halfway"]
        traded = False
        for e in by_time.get(i, ()):
            action = e["event"]
            cash = g+core+sealed+held
            if action == "buy":
                traded = True
                sleeve, sym, n, price = e["sleeve"], e["name"], e["units"], e["px"]
                assert sleeve not in positions and price == opens[sym][i]
                assert (i-hour("2024-07-01")) % W == 1
                gross = (n*price + Q-1) // Q
                assert n*price*85 >= 500*U*Q
                assert fee(gross) == e["fee"] and gross+fee(gross) == e["debit"]
                if sleeve == "g":
                    assert failed is None and sym == winner(closes, i-1)
                    assert e["debit"] <= cap(cash), (key, initial, e, cap(cash))
                    g -= e["debit"]
                else:
                    assert tradable and sym == ETH and closes[ETH][i-2] > closes[ETH][i-2-4*W]
                    core -= e["debit"]
                positions[sleeve] = (i, e)
                fees += e["fee"]
            elif action == "sale":
                traded = True
                sleeve, sym = e["sleeve"], e["name"]
                opened, lot = positions.pop(sleeve)
                assert sym == lot["name"] and opens[sym][i] == e["px"]
                due = scheduled(closes[sym], opened, lot["px"])
                assert i == (min(due, failed+1) if failed and sleeve=="g" else due)
                gross = lot["units"] * e["px"] // Q
                assert gross == e["gross"] >= 5*U and fee(gross) == e["fee"]
                net_sale = gross - fee(gross)
                pnl = net_sale - lot["debit"]
                assert pnl == e["pnl"]
                fees += e["fee"]
                if sleeve == "g":
                    g += net_sale
                    gain = max(0, pnl)
                else:
                    core += net_sale
                    net += pnl
                    high = max(high, net)
                    if failed is not None:
                        since += pnl if opened > failed else min(0, pnl)
            elif action == "sweep":
                amount = e["amount"]
                assert not positions and 0 < amount == min(gain, g-cap(cash))
                swept += amount
                g -= amount
                gpeak -= amount
                risk = amount//4 if tradable else 0
                principal += risk
                core += risk
                sealed += amount-risk
                assert (g, core, sealed) == (e["g"], e["c"], e["sealed"])
            elif action == "growth_halt":
                assert failed is None and e["baseline"] == high
                failed, baseline, since = i, high, 0
            elif action == "quarantine":
                assert failed is not None and "g" not in positions and g == e["amount"]
                held += g
                g = 0
            elif action == "restart":
                seed, decision = e["amount"], i-1
                assert tradable and not positions and failed < decision - 4*W
                sample = [shadow(opens, closes, decision-j*W) for j in range(1, 5)]
                assert sum(x > 0 for x in sample) >= 3 and sum(sample) > 0
                assert list(reversed(sample)) == [v for _, v in e["shadow"]]
                assert [hour(t) for t, _ in e["shadow"]] == [decision-j*W for j in range(4, 0, -1)]
                eligible = min(net-baseline, since, core-principal)
                assert (e["peak"], e["since"], e["eligible"], e["realized"]) == (peak, since, eligible, net)
                assert 5*U <= seed == min(8*U, cap(cash), eligible//2)
                core -= seed
                spent += seed
                failed, g, gpeak = None, seed, seed
            else:
                raise AssertionError(("unexpected base event", e))
            assert min(g, core, sealed, held) >= 0
        for tape in ([opens] if traded else []) + ([closes] if positions else []):
            equity, growth = g+core+sealed+held, g
            for sleeve, (_, lot) in positions.items():
                gross = lot["units"] * tape[lot["name"]][i] // Q
                equity += gross - fee(gross)
                if sleeve == "g":
                    growth += gross - fee(gross)
            peak = max(peak, equity)
            worst = max(worst, 1-equity/peak)
            if failed is None and row["floor"] is not None:
                gpeak = max(gpeak, growth)
                halts = [e for e in by_time.get(i+1, ()) if e["event"] == "growth_halt"]
                if tape is closes:
                    assert bool(halts) == (growth*4 <= gpeak*3)
    assert not positions
    assert (peak, round(100*worst,6), fees) == (row["portfolio_peak"], row["max_drawdown_pct"], row["fees_paid"])
    assert (g, core, sealed, held) == (row["g_cash"], row["core_risk_cash"], row["protected"], row["residual"])
    assert (swept, spent, net) == (row["swept"], row["restart_amount"], row["core_pnl"])


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    data = read("results.json")
    for name, digest in data["inputs_sha256"].items():
        assert sha256((BASE / name).read_bytes()).hexdigest() == digest, name
    rows = data["rows"]
    assert len({(r["window"], r["scenario"], r["start"], r["policy"]) for r in rows}) == len(rows) == 352
    for r in rows:
        assert r["cash"] == sum(r[k] for k in ("g_cash", "core_risk_cash", "protected", "residual"))
        assert r["open_lots"] == r["unsettled_mark"] == 0
        assert r["final_mark"] == r["cash"] == r["start"] + r["growth_pnl"] + r["core_pnl"]
        if r["floor"] is not None:
            assert r["floor"] == r["portfolio_peak"] * 7 // 10
            assert (r["permanent_halt"] is not None) == (r["max_drawdown_pct"] >= 30)
        if r["restarts"]:
            assert r["policy"].endswith("_traded") and r["failures"] >= r["restarts"]
    events = read("trace.json")["events"]
    primary = [r for r in rows if r["scenario"] == "base" and r["window"] == "full"]
    assert primary == read("primary.json") and len(primary) == len(events) == 32
    opens, closes = raw()
    for row in primary:
        key = str(row["start"] // U) + "/" + row["policy"]
        trace_check(row, events[key], opens, closes)
    counts = Counter(e["event"] for path in events.values() for e in path)
    print("PASS", len(rows), "balances,", len(primary), "base histories,", dict(counts))


if __name__ == "__main__":
    main()
