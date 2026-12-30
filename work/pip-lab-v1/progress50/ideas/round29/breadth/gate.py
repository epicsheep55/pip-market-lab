"""Trailing week from completed hourly closes. No selection across sources."""
from decimal import Decimal

SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
HOUR = 3600


def screen(symbol, decision, history):
    if symbol == "":
        return "", None
    if symbol not in SYMBOLS or type(decision) is not int or decision % (6 * HOUR):
        raise ValueError("Unexpected nominee or review time")
    if not isinstance(history, dict) or set(history) != set(SYMBOLS):
        raise ValueError("Expected all seven symbols")
    count = 0
    for ticker in SYMBOLS:
        rows = history[ticker]
        if not isinstance(rows, (tuple, list)) or len(rows) != 169:
            raise ValueError("Expected 169 closes")
        for i, row in enumerate(rows):
            if not isinstance(row, (tuple, list)) or len(row) != 2:
                raise ValueError("Expected a labeled close")
            label, close = row
            if type(label) is not int or label != decision - (169 - i) * HOUR:
                raise ValueError("Invalid hour or gap")
            if not isinstance(close, Decimal) or not close.is_finite() or close <= 0:
                raise ValueError("Invalid close")
        if ticker != symbol and rows[-1][1] > rows[0][1]:
            count += 1
    return (symbol if count >= 4 else ""), count
