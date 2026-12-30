"""Build candidate hunks in memory. This module has no source write path."""
from difflib import unified_diff


def propose(files):
    amended = files.copy()

    def edit(name, old, new):
        text = amended[name]
        if text.count(old) != 1:
            raise ValueError(f"{name} changed. Re-review hunk beginning {old[:50]!r}")
        amended[name] = text.replace(old, new)

    public = "data/spot_public.py"
    research = "core/spot_research.py"
    feed = "data/feeds.py"
    # No fallback to older rows when the maximum timestamp is ambiguous.
    edit(public, "        self._expires = 0.0",
         "        self._expires = 0.0\n        self._conflicts: dict[str, float] = {}")
    edit(public, "        found: dict[str, Spot] = {}",
         """        found: dict[str, Spot] = {}
        ambiguous: set[str] = set()""")
    edit(public, """                found[symbol] = spot
        if not found:""", """                found[symbol] = spot
                ambiguous.discard(symbol)
            elif spot.at == found[symbol].at and spot != found[symbol]:
                ambiguous.add(symbol)
        # A later poll may return just one side of a previously observed conflict.
        self._conflicts = {k: t for k, t in self._conflicts.items() if now - t <= 120}
        for symbol in ambiguous:
            self._conflicts[symbol] = max(found[symbol].at, self._conflicts.get(symbol, -math.inf))
        found = {k: s for k, s in found.items() if s.at > self._conflicts.get(k, -math.inf)}
        if not found:""")
    edit(research, """        for s in usable:
            if duplicate[s.symbol] == 1:
                previous = seen.get(s.symbol)
                current = (s.at, s.price, s.bid, s.ask)
                if previous and (s.at < previous[0] or s.at == previous[0] and current != previous):
                    continue
                seen[s.symbol] = current
                groups[team_for(s.base)][s.symbol] = s
                bases[s.base][s.symbol] = s""",
         """        # A direct caller may also supply conflicting duplicates without a reader.
        repeated = {}
        for s in usable:
            previous = seen.get(s.symbol)
            current = (s.at, s.price, s.bid, s.ask, s.bid_usd, s.ask_usd,
                       s.pct24, s.volume, s.trades, s.high, s.low, s.vwap, s.minimum)
            if previous and s.at < previous[0]:
                continue
            if previous and s.at == previous[0] and current != previous:
                # Remember ambiguity even when this entire poll must be rejected.
                self._last_quotes[s.symbol] = seen[s.symbol] = (s.at,)
                continue
            if duplicate[s.symbol] > 1:
                first = repeated.setdefault((s.symbol, s.at), current)
                if first != current:
                    self._last_quotes[s.symbol] = seen[s.symbol] = (s.at,)
                continue
            seen[s.symbol] = current
            groups[team_for(s.base)][s.symbol] = s
            bases[s.base][s.symbol] = s""")
    # Preserve exact quote units up to a single conversion at the value boundary.
    edit(public, "from dataclasses import dataclass",
         "from dataclasses import dataclass\nfrom decimal import Context, Decimal, localcontext")
    edit(public, '    return Spot(row["symbol"], base, quote, price, pct24, volume, trades, bid, ask,\n'
         '                _number(bid * bid_qty), _number(ask * ask_qty), high, low, vwap, at, minimum)',
         """    def quoted_value(exact):
        value = float(exact)
        # Current panel depth and turnover floors are integers. Never round up onto one.
        if value.is_integer() and Decimal.from_float(value) > exact:
            value = math.nextafter(value, -math.inf)
        return _number(value)

    def depth(price_key, qty_key):
        # Up to 32 integral + 32 fractional digits per validated factor.
        with localcontext(Context(prec=128)):
            return quoted_value(Decimal(str(row[price_key])) * Decimal(str(row[qty_key])))

    volume = quoted_value(Decimal(str(row["quoteVolume"])))
    return Spot(row["symbol"], base, quote, price, pct24, volume, trades, bid, ask,
                depth("bidPrice", "bidQty"), depth("askPrice", "askQty"), high, low, vwap, at, minimum)""")
    # Count only blockers belonging to a completed panel row.
    counter = '                keep.update(x["agent"] for x in p["votes"] if x["vote"] == "NO")'
    edit(research, counter + "\n", "")
    anchor = "                    valid_until=min(s.at, btc.at if btc else s.at) + EXPIRY))"
    edit(research, anchor, anchor + "\n" + counter)
    # Enforce the public price floor also for direct, synthetic inputs.
    edit(research, "                and s.high >= s.low and s.bid < s.ask and finite(s.pct24)",
         "                and s.price >= 1e-32 and s.high >= s.low and s.bid < s.ask and finite(s.pct24)")
    # Choose the latest completed 5m candle by the snapshot clock, independent of row order.
    edit(feed, "def _binance_rows(payload, *, peg: bool)", "def _binance_rows(payload, *, peg: bool, at: float)")
    edit(feed, """    # The last candle may have just opened. Require real trades in the last closed one.
    if not rows[-2][5] or not _count(payload[-2][8]):""",
         """    # Validate the most recent completed candle, even in a shuffled or closed-only batch.
    if any(row[0] > at for row in rows):
        raise ValueError("future kline")
    closed = max((i for i, row in enumerate(rows) if row[0] + 300 <= at),
                 key=lambda i: rows[i][0], default=None)
    if closed is None or not rows[closed][5] or not _count(payload[closed][8]):""")
    edit(feed, '_binance_rows(payload, peg=symbol == "USDC")', '_binance_rows(payload, peg=symbol == "USDC", at=at)')
    # Avoid rounding an exact -10% change up across the strict research threshold.
    edit(feed, "from dataclasses import dataclass, replace",
         "from dataclasses import dataclass, replace\nfrom decimal import Context, Decimal, localcontext")
    edit(feed, "    return (prices[-1][2] / previous - 1) * 100, (highs - lows) / previous * 100, stamp",
         """    with localcontext(Context(prec=48)):
        base = Decimal(str(previous))
        change = (Decimal(str(prices[-1][2])) - base) * 100 / base
        span = (Decimal(str(highs)) - Decimal(str(lows))) * 100 / base
    return float(change), float(span), stamp""")
    return amended


def diff(before, after):
    return "".join(
        line
        for name in sorted(before)
        for line in unified_diff(before[name].splitlines(True), after[name].splitlines(True),
                                 fromfile="a/" + name, tofile="b/" + name)
    )
