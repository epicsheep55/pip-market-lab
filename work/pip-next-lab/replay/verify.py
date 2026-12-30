"""Offline consistency checks and sensitivity diagnostics for the saved replay."""
import json
import random
from decimal import Decimal as D

import fast_reversal as r


def interval(trades):
    # Match the old study's deterministic seven-day circular resampling of daily net.
    days = [0] * ((r.END - r.START) // 86400)
    for trade in trades:
        units = trade["net"] * 10**8
        r.require(units == int(units), "Precision assumption failed")
        days[(trade["sell"] - r.START - 1) // 86400] += int(units)
    blocks, remainder = divmod(len(days), 7)
    doubled = days * 2
    windows = [sum(doubled[i:i + 7]) for i in range(len(days))]
    tails = [sum(doubled[i:i + remainder]) for i in range(len(days))]
    rng = random.Random(19)
    draws = sorted(sum(rng.choice(windows) for _ in range(blocks)) + rng.choice(tails)
                   for _ in range(10000))
    return [D(draws[k]) / 10**8 for k in (250, 9749)]


def main():
    bars, inputs = r.historical_data()
    saved = json.loads((r.HERE / "fast_reversal.json").read_bytes())
    r.require(saved["sources"] == inputs, "Input hashes changed")
    ticks = list(r.signals(bars))
    r.require(ticks == saved["signals"], "Signal list changed")
    # Changing the signal candle (which is still open) cannot affect that signal.
    altered = bars.copy()
    for t in ticks:
        altered[t] = (D(1),) * 5
    r.require(list(r.signals(altered)) == ticks, "Signal used a future bar")
    # A simultaneous stop and target must settle at the stop bar's low.
    synthetic = {0: tuple(map(D, (100, 120, 80, 100, 1000)))}
    r.require(r.close(synthetic, 0) == (300, 80, "stop"), "Ambiguous exit ordering")
    prior = r.replay(bars, ticks, budget="8")
    r.require(interval(prior["trades"]) == [D("-0.4637715"), D("0.3256005")],
              "Legacy uncertainty mismatch")
    primary = r.replay(bars, ticks)
    r.require(json.loads(json.dumps(primary, default=str)) == saved["cases"]["base_8_28"],
              "Saved primary replay changed")
    low = r.replay(bars, ticks, fee=21000, stress=True)
    full = r.replay(bars, ticks, full=True)
    r.require(full["n"] == 0 and full["skips"] == {"full reserve": len(ticks)},
              "Full reserve unexpectedly passed")
    print("Checks passed. Seven-day circular interval", interval(primary["trades"]))
    print("Lower fee plus extra 1% exit stress", low["net"], "on", low["n"], "trades")


if __name__ == "__main__":
    main()
