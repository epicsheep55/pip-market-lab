"""One invented unit, one invented spot market. No price files or accounts."""
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_DOWN


DECISION = int(datetime(2001, 1, 1, tzinfo=timezone.utc).timestamp())
RULE = dict(minimum="1", maximum="100", step="1", tick="0.0001",
            quote_min="0.1", quote_max="100", min_funds="0.1", quote_step="0.0001")
ENTRY = D("0.4990")
BUY = D("0.4995")
STOP = BUY * D("0.85")


def hour(offset):
    return DECISION + offset * 3600


def stamp(offset):
    return datetime.fromtimestamp(hour(offset), timezone.utc).strftime("%Y-%m-%dT%H:00Z")


def proceeds(raw, micro):
    # Quantizing is exact for the chosen power-of-ten tick.
    sell = (D(raw) * D(".999")).quantize(D(".0001"), rounding=ROUND_DOWN)
    return sell, sell * D(".999") - D(micro) / 1_000_000


def sale(offset, reason, raw, micro):
    debit = BUY * D("1.001") + D(micro) / 1_000_000
    sell, credit = proceeds(raw, micro)
    return dict(entry=stamp(1), exit=stamp(offset), reason=reason, units=D(1),
                buy=BUY, sell=sell, debit=debit, credit=credit,
                net=credit-debit, gross=D(raw)-ENTRY)


def fixture(close="0.5010", micro=0, *, seven="0.5300", eight="0.5050",
            last="0.5200", stop=None, gap=None):
    bars = {hour(h): dict(open="0.5000", low="0.4900", close="0.5000")
            for h in range(1, 26)}
    bars[hour(1)]["open"] = str(ENTRY)
    bars[hour(6)]["close"] = close
    bars[hour(7)]["close"] = seven
    bars[hour(8)]["open"] = eight
    bars[hour(25)]["open"] = last
    for bar in bars.values():
        bar["low"] = str(min(map(D, bar.values())))
    if stop is not None:
        bar = bars[hour(stop)]
        if gap is not None:
            bar["open"] = gap
        bar["low"] = str(min(STOP, D(bar["open"])))
        old = sale(stop, "stop", bar["low"], micro)
    else:
        old = sale(25, "time", last, micro)
    return DECISION, {k: str(v) for k, v in old.items()}, RULE.copy(), bars, micro
