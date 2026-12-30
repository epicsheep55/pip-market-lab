"""PIP-377 synthetic prices and independent exact one-unit accounting."""
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR

START = int(datetime(2001, 1, 1, tzinfo=timezone.utc).timestamp())
RULE = dict(minimum="1", maximum="100", step="1", tick="0.0001",
            quote_min="0.1", quote_max="100", min_funds="0.1", quote_step="0.0001")
ENTRY = D("0.4990")
BUY = D("0.4995")
STOP = BUY * D("0.85")


def hour(h):
    return START + 3600*h


def stamp(h):
    return datetime.fromtimestamp(hour(h), timezone.utc).strftime("%Y-%m-%dT%H:00Z")


def debit(opening, micro):
    buy = (D(opening)*D("1.001")).quantize(D(".0001"), rounding=ROUND_CEILING)
    return buy*D("1.001") + D(micro)/1_000_000


def sale(h, reason, raw, micro):
    sell = (D(raw)*D(".999")).quantize(D(".0001"), rounding=ROUND_FLOOR)
    credit = sell*D(".999") - D(micro)/1_000_000
    cost = debit(ENTRY, micro)
    return dict(entry=stamp(1), exit=stamp(h), reason=reason, units=D(1),
                buy=BUY, sell=sell, debit=cost, credit=credit,
                net=credit-cost, gross=D(raw)-ENTRY)


def prices():
    bars = {hour(h): dict(open=D(".5000"), low=D(".4900"), close=D(".5000"))
            for h in range(-1, 50)}
    bars[hour(1)]["open"] = ENTRY
    bars[hour(17)]["close"] = D(".6000")
    bars[hour(19)]["open"] = D(".6000")
    bars[hour(25)]["open"] = D(".5100")
    bars[hour(49)]["open"] = D(".5200")
    return bars
