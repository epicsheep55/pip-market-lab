"""Independent offline checks for three public paper studies. Python 3.12."""
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json


raw = Path(__file__).with_name("Inputs.json").read_bytes()
assert sha256(raw).hexdigest() == "cbcd242f07eb852c0da37c2ad12e50fcdd93cdd55d183bdf2ae2444e4a1e8cd5"
data = json.loads(raw)


def near(x, y):
    assert abs(D(x) - D(y)) < D("1e-9"), (x, y)


def crypto():
    prices = data["CryptoTrade_2023"]
    bull, bear = ("10-01", "12-01"), ("04-12", "06-16")
    flat = {"BTC": ("06-17", "08-25"), "ETH": ("06-20", "08-31"), "SOL": ("07-08", "08-31")}
    expected = {"BTC": [39.66, -0.83, -15.61], "ETH": [22.59, -1.91, -12.24], "SOL": [176.72, -3.23, -36.08]}
    holds = {}
    for token, bars in prices.items():
        values = []
        for first, last in (bull, flat[token], bear):
            a, b = D(bars[first]), D(bars[last])
            # Starting inventory is free, the other half requires a purchase.
            ending = 1_000_000 * b / a - 500_000 * D(".004") - a * D(".00147")
            values.append(round(float(ending / 10000 - 100), 2))
        assert values == expected[token]
        holds[token] = values
    a, b = (D(prices["ETH"][d]) for d in ("10-01", "10-02"))
    cost = 150000 * D(".004") + a * D(".00147")
    example = 350000 - cost + 650000 * b / a
    near(example, "1023833.466349131")
    return dict(hold_pct_bull_sideways_bear=holds, first_step_cost=cost, mark=example,
                agent_pct=example / 10000 - 100, unchanged_pct=(b/a - 1)*50,
                full_allocation_after_purchase_pct=(b/a - 1)*100-D(".2")-a*D(".00147")/10000,
                full_asset_before_cost_pct=(b/a - 1)*100)


def contest():
    src = data["TradeRank"]
    records = src["trades"]
    assert len(records) == 335 and src["equity_count"] == 319
    assert sum(src["decision_counts"].values()) == 308
    final = {p["competitor_id"]: p for p in src["equity"]}
    assert len(final) == len(src["standings"]) == 11
    overview = {}
    counts = Counter()
    for row in src["standings"]:
        who = row["competitor_id"]
        these = [r for r in records if r["competitor_id"] == who]
        fees = sum(D(r["fee"]) for r in these)
        entered = sum(D(r["fee"]) for r in these if not r["realized_pnl"])
        originally_realized = sum(D(r["realized_pnl"] or 0) for r in these)
        crypto_net = D(0)
        for r in these:
            asset = "crypto" if r["symbol"].endswith("USDT") else "stock"
            counts[asset+"_fills"] += 1
            counts[asset+"_closes"] += bool(r["realized_pnl"])
            if asset == "crypto":
                crypto_net += D(r["realized_pnl"]) if r["realized_pnl"] else -D(r["fee"])
        near(fees, row["total_fees"])
        near(entered, -D(row["unrealized_pnl"]))
        near(originally_realized, row["realized_pnl"])
        net = originally_realized - entered
        near(net, row["total_pnl"])
        near(net / 100, row["return_pct"])
        near(10000 + net, final[who]["equity"])
        near(10000 + net, final[who]["cash_balance"])
        assert D(final[who]["position_value"]) == D(final[who]["unrealized_pnl"]) == 0
        assert sum(bool(r["realized_pnl"]) for r in these) == int(row["total_trades"])
        overview[who] = dict(crypto=crypto_net, total=net, fees=fees, entry_fees=entered)
    trips, active = [], {}
    for r in sorted((r for r in records if r["competitor_id"] == "moonshot"), key=lambda r: r["timestamp"]):
        symbol = r["symbol"]
        q, px, fee = D(r["size"]), D(r["price"]), D(r["fee"])
        assert q > 0 and px > 0 and symbol.endswith("USDT")
        if not r["realized_pnl"]:
            assert symbol not in active
            near(fee, D(r["total"])/1000)
            near(px*q, D(r["total"])-fee)
            active[symbol] = r
        else:
            start = active.pop(symbol)
            assert start["timestamp"] < r["timestamp"] and start["side"] != r["side"]
            near(q, start["size"])
            near(fee, q*px/1000)
            direction = 1 if start["side"] == "buy" else -1
            realized = (px-D(start["price"]))*direction*q-fee
            near(realized, r["realized_pnl"])
            assert r["final"] == (r["model"] == "Kimi K3")
            trips.append(dict(symbol=symbol, long=direction==1, final=r["final"],
                              net=realized-D(start["fee"]), close=r["timestamp"]))
    assert len(trips) == 13 and not active
    total = sum(r["net"] for r in trips)
    near(total, overview["moonshot"]["total"])
    all_fees = sum(v["fees"] for v in overview.values())
    assert round(all_fees, 2) == D("446.11")
    labels = src["moonshot_decision_labels"]
    assert len(labels) == 28 and all(model == "Kimi K2.7 Code" for _, model in labels)
    curve = src["moonshot_equity_path"]
    assert len(curve) == 29 and curve == sorted(curve)
    peak, largest_drop = D(10000), D(0)
    for stamp, value in curve:
        peak = max(peak, D(value))
        largest_drop = max(largest_drop, (1 - D(value)/peak)*100)
    near(largest_drop, "7.364153376368024")
    # Endpoints from the publisher's Season 6 report, rounded to whole cents.
    sol_hold = (D("75.01")/D("71.68")*D(".999")**2-1)*100
    def subset(rows):
        return dict(count=len(rows), profitable=sum(r["net"] > 0 for r in rows), net=sum(r["net"] for r in rows))
    return dict(counts=counts, competition=overview, all_fees=all_fees, peak_drawdown_pct=largest_drop,
                hypothetical_fully_invested_SOL_pct=sol_hold,
                profitable_total=sum(r["total"]>0 for r in overview.values()),
                profitable_crypto=sum(r["crypto"]>0 for r in overview.values()), moonshot=trips,
                regular=subset([r for r in trips if not r["final"]]),
                forced=subset([r for r in trips if r["final"]]),
                longs=subset([r for r in trips if r["long"]]), shorts=subset([r for r in trips if not r["long"]]),
                without_best=total-max(r["net"] for r in trips))


def board():
    # Cash ledger and marked inventory reconstruction, with no calls to the author's engine.
    rows = data["nobacktest"]
    assert sum(rows["kinds"].values()) == 1114 and "llm" not in rows["kinds"]
    rules = rows["rules"]
    friction = rules["taker_fee"] + rules["slippage"]
    report = {}
    ticks = rows["price_funding"]
    assert len(ticks) == 383
    for name in sorted({a for r in rows["equity"].values() for a in r}):
        cash, fees, funding, holdings = 10000, 0, 0, {}
        prev, marks, decisions, fills, flat = None, 0, 0, 0, []
        for date, obs in sorted(ticks.items()):
            if name not in rows["equity"][date]:
                assert marks == 0
                continue
            now = datetime.fromisoformat(date)
            elapsed = min((now-prev).total_seconds()/3600, 6) if prev else 0
            prev = now
            inv = {k: q*obs[k][0] for k, q in holdings.items()}
            debit = sum(v*obs[k][1]*elapsed for k, v in inv.items())
            cash -= debit
            funding -= debit
            before = cash + sum(inv.values())
            if name in rows["targets"][date]:
                decisions += 1
                policy = rows["targets"][date][name]
                assert sum(map(abs, policy.values())) <= 2 and all(abs(x) <= 1 for x in policy.values())
                for k in sorted(set(policy) | set(inv)):
                    value = policy.get(k, 0)*before
                    change = value - inv.get(k, 0)
                    if value != 0 and abs(change) < 0.02*before or change == 0:
                        continue
                    charge = abs(change)*friction
                    cash -= change + charge
                    fees += charge
                    fills += 1
                    if value:
                        holdings[k] = value/obs[k][0]
                    else:
                        del holdings[k]
                        if not holdings and name == "btc-trend":
                            flat.append([date, round(cash-10000, 2)])
            equity = cash + sum(q*obs[k][0] for k,q in holdings.items())
            assert round(equity, 2) == rows["equity"][date][name], (name, date, equity)
            marks += 1
        report[name] = dict(equity=round(equity,2), charges=round(fees,4), signed_funding=round(funding,4),
                            decisions=decisions, fills=fills, checked_marks=marks, open_count=len(holdings))
        if name == "btc-trend":
            report[name]["cash_after_first_close_minus_start"] = flat
    assert sum(r["checked_marks"] for r in report.values()) == 3828
    assert sum(r["decisions"] for r in report.values()) == 1114
    return report


if __name__ == "__main__":
    result = {"CryptoTrade": crypto(), "TradeRank": contest(), "nobacktest": board()}
    print(json.dumps(result, default=lambda d: str(round(d,9)), indent=2))
