"""Invented price ticks and fees. No files, providers or account connections."""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations


@dataclass(frozen=True)
class Bar:
    slot: int
    closes: tuple[int, ...]
    high: int = 0
    volume: int = 0


@dataclass(frozen=True)
class Case:
    market: str
    start: F
    fraction: F
    flat: F
    rate: F
    bars: tuple[Bar, ...]


def stock_tape():
    # Rotate three fictional funds across columns. The defensive pair changes.
    history = ((10000, 10000, 10000), (10050, 9950, 9600),
               (10000, 10000, 10100), (10020, 9980, 10000))
    exits = ((10060, 10040, 10150), (9990, 9970, 10030),
             (10180, 10160, 9960), (9910, 9930, 9770))
    for i, end in enumerate(exits):
        shift = i % 3
        for j, prices in enumerate((*history, (10000, 10000, 10000), end)):
            yield Bar(6 * i + j, prices[shift:] + prices[:shift])


def crypto_tape():
    # One fictional token. The apparent 30% win lacks sufficient prior volume.
    for i, (volume, end) in enumerate(((150, 10100), (175, 9950), (149, 13000),
                                      (160, 10600), (180, 9800))):
        for j, close in enumerate((9800, 9850, 9900, 9980, 10000, end)):
            yield Bar(6 * i + j, (close,), close + 20, volume if j == 3 else 100)


STOCKS = Case("Stocks", F(1000), F(1), F(1), F("0.0005"), tuple(stock_tape()))
CRYPTO = Case("Crypto", F(8), F("0.1"), F("0.005"), F("0.0025"), tuple(crypto_tape()))


def select(market, history):
    """Accept only the four closed bars before entry. Return column indices."""
    if len(history) != 4:
        raise ValueError("Expected four completed bars")
    if market == "Crypto":
        # Adapted from Pip's opening range and volume confirmation.
        previous, last = history[:3], history[3]
        confirmed = last.closes[0] > max(bar.high for bar in previous)
        baseline = F(sum(bar.volume for bar in previous), 3)
        return (0,) if confirmed and last.volume >= F(3, 2) * baseline else ()
    if market != "Stocks":
        raise ValueError("Unknown market")
    # Pip's worst joint day rule, reduced from four-of-nine to two-of-three.
    changes = [
        [round((F(b, a) - 1) * 10**12) for a, b in zip(old.closes, new.closes, strict=True)]
        for old, new in zip(history, history[1:])
    ]

    def worst_day(pair):
        return min(sum(day[j] for j in pair) for day in changes)

    return max(combinations(range(3), 2), key=worst_day)


@dataclass(frozen=True)
class Round:
    number: int
    columns: tuple[int, ...]
    principal: F
    fees: F
    change: F
    cash: F


def replay(case, *, charge=True, omit=None):
    """Carry settled cash forward and close every position before the next signal."""
    if not case.bars or len(case.bars) % 6:
        raise ValueError("Incomplete window")
    if not 0 < case.fraction <= 1 or min(case.flat, case.rate) < 0 or case.start <= 0:
        raise ValueError("Invalid funding assumptions")
    width = {"Stocks": 3, "Crypto": 1}[case.market]
    for index, bar in enumerate(case.bars):
        if type(bar.slot) is not int or bar.slot != index or len(bar.closes) != width:
            raise ValueError("Missing, duplicate or unordered bar or asset")
        if any(type(p) is not int or p <= 0 for p in bar.closes):
            raise ValueError("Missing or invalid close")
        if case.market == "Crypto" and (
            type(bar.high) is not int or bar.high < bar.closes[0]
            or type(bar.volume) is not int or bar.volume <= 0
        ):
            raise ValueError("Invalid high or volume")

    cash = case.start
    flat, rate = (case.flat, case.rate) if charge else (F(0), F(0))
    rows = []
    for i in range(0, len(case.bars), 6):
        number = i // 6 + 1
        picks = select(case.market, case.bars[i:i + 4])
        entry, exit_bar = case.bars[i + 4:i + 6]
        principal = fees = change = F(0)
        if picks and number != omit:
            fixed = flat * len(picks)
            principal = (case.fraction * cash - fixed) / (1 + rate)
            if principal <= 0:
                raise ValueError("Budget cannot cover opening charges")
            sale = sum(principal / len(picks) * F(exit_bar.closes[j], entry.closes[j])
                       for j in picks)
            fees = 2 * fixed + rate * (principal + sale)
            change = sale - principal - fees
            cash += change
            if cash < 0:
                raise ValueError("Exit would overdraw cash")
        rows.append(Round(number, picks, principal, fees, change, cash))
    return rows


def compare(case):
    gross = replay(case, charge=False)
    best = max(gross, key=lambda r: r.change)
    if best.change <= 0:
        raise ValueError("No winning round to remove")
    # This is an after-the-fact sensitivity test. Never use best in select().
    return best.number, {
        "Gross": gross,
        "After costs": replay(case),
        "Gross without best": replay(case, charge=False, omit=best.number),
        "Net without best": replay(case, omit=best.number),
    }
