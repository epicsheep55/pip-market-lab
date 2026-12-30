"""Entirely synthetic filtered receipts. No external calls or upstream imports."""

PRIMARY = dict.fromkeys(
    "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split(),
    "XNAS")
PRIMARY.update(TEVA="XNYS", SPY="ARCX", VNQ="ARCX")


def fixture():
    """Return independent synthetic quote-filter outputs at 18:00 and 18:15 UTC."""
    def make(minute):
        stamp = f"2026-12-30T18:{minute:02d}:00.000000000Z"
        rows = []
        for symbol, primary in sorted(PRIMARY.items()):
            row = dict(symbol=symbol, country="US", primary=primary, currency="USD",
                       venue="IEX", status="missing", eligible=False)
            if symbol == "AAPL":
                row.update(source_utc=stamp, age_ms=0, status="recent IEX",
                           bid="99.99", ask="100.01", spread_bps="2.00",
                           bid_round_lots=1, ask_round_lots=1)
            rows.append(row)
        return dict(research_only=True, orders=0, source="Alpaca IEX only",
                    observed_utc=stamp, requested=21, received=1, recent=1, rows=rows)
    return make(0), make(15)
