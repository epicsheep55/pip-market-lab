"""Deterministic synthetic normalized snapshots. No external data."""
from dataclasses import replace
from screen import Quote, Market, Budget

NOW = 1_798_480_000
WIDTHS = (1_000, 5_000, 20_000)
CASES = ("dense", "noisy", "large")
VENUES = ("A", "B", "C", "D", "E", "F")


def snapshot(size, case):
    if type(size) is not int or size not in WIDTHS or case not in CASES:
        raise ValueError("unsupported synthetic series")
    dense = case == "dense"
    quotes = []
    catalog = {}
    last = {}
    providers = {v: Budget(4) for v in VENUES}
    if not dense:
        providers["E"] = Budget(4, blocked_until=NOW + 120)
        providers["F"] = Budget(4, denied=True)
    for i in range(size):
        j = i % 40
        if not dense and j in (5, 11, 17):
            # Exact duplicate, older copy and conflicting same-time copy.
            previous = quotes[-1]
            quotes.append({5: previous, 11: replace(previous, at=previous.at - 1),
                           17: replace(previous, ask=previous.ask + 1)}[j])
            continue
        ident = i - 1 if not dense and j == 23 else i
        venue, pair = VENUES[(i * 11 + i // 40) % 6], f"listing-{i}"
        asset, group = f"verified-{ident}", f"group-{(ident * 7) % 9}"
        bid = 100_000 + (i * 17_231 % 4_000_000)
        ask = bid + max(1, bid * (1 + i % 15) // 10000)
        depth = 10**6 * (4_000 + i % 101)
        q = Quote(venue, pair, NOW - (i % 53), bid, ask, depth, depth, (2_000_000 + 13*i) * 10**6)
        m = Market(asset, group, ("USDT", "USDC", "USD")[i % 3], 500_000)
        if not dense:
            if j == 0:
                q = replace(q, at=NOW-61)
            elif j == 1:
                q = replace(q, at=NOW+1)
            elif j == 2:
                m = replace(m, asset="")
            elif j == 3:
                m = replace(m, enabled=False)
            elif j == 6:
                q = replace(q, bid=True)
            elif j == 7:
                q = replace(q, ask=q.bid)
            elif j == 8:
                q = replace(q, ask=q.bid * 2)
            elif j == 9:
                q = replace(q, volume=999_999 * 10**6)
            elif j == 12:
                m = replace(m, minimum=5 * 10**6)
            elif j == 13:
                q = replace(q, buy_depth=100_000)
            elif j in (14, 15, 19):
                last[asset] = NOW - i % 299
            elif j in (18, 24, 25):
                q = replace(q, sell_depth=250 * 10**6)
            elif j == 20:
                q = replace(q, venue="unknown")
            elif j == 21:
                q = replace(q, pair="bad token")
            elif j == 33:
                m = replace(m, denomination="GBP")
            elif j == 35:
                q = replace(q, at=NOW-60)
        catalog[(venue, pair)] = m
        quotes.append(q)
    return dict(quotes=quotes, catalog=catalog, providers=providers, now=NOW,
                ticket=3_100 * 10**6 if case == "large" else 620_000,
                capacity=12, last=last)
