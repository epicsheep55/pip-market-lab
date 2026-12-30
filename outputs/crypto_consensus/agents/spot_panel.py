"""Pure heuristic research on public spot observations.

Confidence grades observation freshness and lookback timing. The checks share
inputs and their tally has no interpretation as a probability of future returns.
All turnover and best-level values stay in the pair's native quote units.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext


@dataclass(frozen=True, slots=True)
class _Rules:
    turnover: int
    trades: int
    side: int
    spread_bps: float
    range_pct: float
    rise_pct: float
    btc_floor_pct: float


# Screening assumptions, without historical calibration. Heavily traded teams
# face tighter spreads. Volatile themes tolerate a wider daily range but need
# a firmer BTC backdrop, and memes also need substantial two-sided liquidity.
_RULES = {
    #                     turnover  trades  side  bps  range  rise  BTC floor
    "majors":         _Rules(25_000_000, 50_000, 5000,  5, 14,  6,   -4),
    "networks":       _Rules( 8_000_000, 25_000, 1500,  9, 19,  8,   -3.5),
    "scaling":        _Rules( 3_500_000, 16_000,  700, 13, 22,  9,   -3.25),
    "defi":           _Rules( 4_000_000, 14_000,  900, 11, 20,  8.5, -3.5),
    "ai":             _Rules( 5_000_000, 22_000, 1000, 12, 25, 11,   -3),
    "infrastructure": _Rules( 3_000_000, 12_000,  600, 14, 18,  7.5, -3.25),
    "gaming":         _Rules( 2_500_000, 11_000,  500, 16, 24, 10,   -2.75),
    "payments":       _Rules( 7_500_000, 20_000, 1400,  8, 15,  6.5, -3.75),
    "memes":          _Rules(12_000_000, 40_000, 2000, 10, 30, 14,   -2.5),
}

VETOES = ("MARKET_RISK", "LIQUIDITY_DATA")
AGENTS = (*VETOES, "TURNOVER", "ACTIVITY", "DIRECTION", "RANGE_POSITION",
          "VWAP", "OVEREXTENSION", "BEST_BID", "BEST_ASK", "CHANGE_5M", "CHANGE_15M")
MAX_AGE = 120
MAX_GAP = 150
_WINDOWS = (300, 900)


def _number(x, low=1e-20, high=1e20):
    # Bounding both magnitudes keeps ratios finite, including on malformed input.
    return type(x) in (int, float) and low <= x <= high


def _problem(s, now):
    if s is None:
        return "Missing snapshot"
    if not _number(now) or not _number(getattr(s, "at", None)) or not 0 <= now - s.at <= MAX_AGE:
        return "Stale or invalid snapshot time"
    base, quote = getattr(s, "base", None), getattr(s, "quote", None)
    if (not isinstance(base, str) or len(base) > 32 or not base.isalnum() or base != base.upper()
            or not isinstance(quote, str) or quote not in ("USDT", "USDC") or base == quote
            or getattr(s, "symbol", None) != base + quote):
        return "Invalid spot pair"
    for field in ("price", "volume", "trades", "bid", "ask", "bid_usd", "ask_usd",
                  "high", "low", "vwap"):
        if not _number(getattr(s, field, None)):
            return f"Invalid {field.replace('_usd', ' level')}"
    if int(s.trades) != s.trades:
        return "Invalid trade count"
    if not _number(getattr(s, "pct24", None), -100) or s.pct24 <= -100:
        return "Invalid 24h change"
    if getattr(s, "minimum", None) is not None and not _number(s.minimum):
        return "Invalid pair minimum"
    if s.bid >= s.ask:
        return "Crossed or locked quote"
    if not (s.low < s.high and s.low <= s.price <= s.high and s.low <= s.vwap <= s.high):
        return "Inconsistent 24h range"
    return ""


def _changes(history, spot):
    """Keep actual observations on or just before the targets, after the last gap."""
    at, current = getattr(spot, "at", None), getattr(spot, "price", None)
    if not _number(at) or not _number(current) or not isinstance(history, (tuple, list)):
        return {}, "Missing history"
    anchors = {}
    issue = "Need continuous observations"
    previous = previous_price = None
    for point in history:
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            return {}, "Malformed history"
        stamp, price = point
        if (not _number(stamp) or not _number(price) or stamp > at
                or (previous is not None and stamp < previous)):
            return {}, "Invalid or out-of-order history"
        if previous is not None and stamp - previous > MAX_GAP:
            anchors.clear()
            issue = f"History gap over {MAX_GAP}s"
        if stamp == previous or stamp == at:
            if price != (current if stamp == at else previous_price):
                return {}, "Conflicting prices at one time"
            previous, previous_price = stamp, price
            continue
        previous, previous_price = stamp, price
        age = at - stamp
        for target in _WINDOWS:
            if target <= age <= target + 90:
                anchors[target] = (age, 100 * (current - price) / price)
    if previous is not None and at - previous > MAX_GAP:
        return {}, f"History gap over {MAX_GAP}s"
    return anchors, issue


def observed_moves(history, spot) -> tuple[float | None, float | None]:
    """5m and 15m changes in percentage points, using the same windows as the votes."""
    changes, _ = _changes(history, spot)
    return (changes[300][1] if 300 in changes else None,
            changes[900][1] if 900 in changes else None)


def _vote(agent, condition, reason, confidence=0):
    choice = "WAIT" if condition is None else ("YES" if condition else "NO")
    return dict(agent=agent, vote=choice, reason=reason, confidence=confidence)


def _reading(value, limit, fmt=".3g"):
    """Do not display a near miss as exactly meeting its limit."""
    shown = format(value, fmt)
    if value != limit and shown == format(limit, fmt):
        return ("<" if value < limit else ">") + shown
    return shown


def _market(s, btc, now, rules, grade):
    issue = _problem(btc, now)
    if issue or btc.base != "BTC" or btc.quote != s.quote:
        return _vote("MARKET_RISK", None, "BTC reference · " + (issue or "Wrong pair"))
    span = 100 * (s.high - s.low) / s.vwap
    change = _reading(btc.pct24, rules.btc_floor_pct, "+.2f")
    return _vote("MARKET_RISK", btc.pct24 >= rules.btc_floor_pct and span <= rules.range_pct,
                 f"{btc.symbol} 24h {change}% (min {rules.btc_floor_pct:g}%), "
                 f"24h span/VWAP {_reading(span, rules.range_pct)}% (max {rules.range_pct:g}%)",
                 min(grade, round(100 - 50 * (now - btc.at) / MAX_AGE)))


def _liquidity(s, spread, rules, grade):
    # Require a basic floor even when a team could spare two NO votes.
    side = rules.side / 5
    weakest = min(s.bid_usd, s.ask_usd)
    midpoint = (s.bid + s.ask) / 2
    distance = abs(s.price - midpoint) * 10_000 / midpoint
    cap = 3 * rules.spread_bps
    checks = (
        (spread <= rules.spread_bps,
         f"Spread {_reading(spread, rules.spread_bps)} bps (max {rules.spread_bps:g})"),
        (weakest >= side, f"Thinner side {_reading(weakest, side, ',.0f')} {s.quote} (min {side:,.0f})"),
        (distance <= cap, f"Last vs mid {_reading(distance, cap)} bps (max {cap:g})"),
        (s.volume >= rules.turnover / 5, f"24h turnover below {rules.turnover / 5:,.0f} {s.quote}"),
        (s.trades >= rules.trades / 5, f"24h trades below {rules.trades / 5:,.0f}"),
    )
    miss = next((reason for ok, reason in checks if not ok), None)
    return _vote("LIQUIDITY_DATA", miss is None, miss or checks[0][1], grade)


def _tally(votes, spread):
    yes = sum(v["vote"] == "YES" for v in votes)
    waiting = sum(v["vote"] == "WAIT" for v in votes)
    vetoes = [v["agent"] for v in votes if v["agent"] in VETOES and v["vote"] != "YES"]
    passed = yes >= 10 and not vetoes and not waiting
    blocked = []
    if not passed:
        # Prioritize vetoes and incomplete windows over ordinary threshold misses.
        for v in sorted(votes, key=lambda v: v["agent"] not in VETOES and v["vote"] != "WAIT"):
            if v["vote"] != "YES" and v["reason"] not in blocked:
                blocked.append(v["reason"])
    return dict(votes=votes, yes=yes, waiting=waiting, vetoes=vetoes,
                passed=passed, blocked=blocked[:3], spread_bps=spread)


def evaluate(s, team: str, btc, history: tuple[tuple[float, float], ...], now: float) -> dict:
    """Evaluate one snapshot and prior, oldest-first observations of this exact pair."""
    issue = _problem(s, now)
    spread = None
    if not issue:
        # Decimal input preserves an inclusive basis-point boundary at tick precision.
        with localcontext(Context(prec=40)):
            bid, ask = Decimal(str(s.bid)), Decimal(str(s.ask))
            spread = float((ask - bid) * 20_000 / (ask + bid))
    rules = _RULES.get(team) if isinstance(team, str) else None
    if team == "stable":
        issue = "Stable pairs are observation only"
    elif team == "other" or (not issue and not s.base.isascii()):
        issue = "Unclassified pairs are observation only"
    elif not rules:
        issue = "Unknown team, observation only"
    if issue:
        return _tally([_vote(agent, None, issue) for agent in AGENTS], spread)

    # Freshness grades decline from 100 to 50 across the accepted time window.
    grade = round(100 - 50 * (now - s.at) / MAX_AGE)
    location = 100 * (s.price - s.low) / (s.high - s.low)
    rise = 100 * (s.price - s.low) / s.low
    votes = [
        _market(s, btc, now, rules, grade),
        _liquidity(s, spread, rules, grade),
        _vote("TURNOVER", s.volume >= rules.turnover,
              f"24h {_reading(s.volume, rules.turnover, ',.0f')} {s.quote} (min {rules.turnover:,})", grade),
        _vote("ACTIVITY", s.trades >= rules.trades,
              f"24h trades {s.trades:,.0f} (min {rules.trades:,})", grade),
        _vote("DIRECTION", s.pct24 > 0, f"24h change {s.pct24:+.3g}% (need positive)", grade),
        _vote("RANGE_POSITION", location >= 55,
              f"24h range position {_reading(location, 55)}% (min 55%)", grade),
        _vote("VWAP", s.price > s.vwap, f"Vs 24h VWAP {100 * (s.price - s.vwap) / s.vwap:+.3g}% "
              "(need positive)", grade),
        _vote("OVEREXTENSION", rise <= rules.rise_pct,
              f"Above 24h low {_reading(rise, rules.rise_pct)}% (max {rules.rise_pct:g}%)", grade),
        _vote("BEST_BID", s.bid_usd >= rules.side,
              f"Best bid {_reading(s.bid_usd, rules.side, ',.0f')} {s.quote} (min {rules.side:,})", grade),
        _vote("BEST_ASK", s.ask_usd >= rules.side,
              f"Best ask {_reading(s.ask_usd, rules.side, ',.0f')} {s.quote} (min {rules.side:,})", grade),
    ]
    changes, gap = _changes(history, s)
    for target in _WINDOWS:
        name = f"CHANGE_{target // 60}M"
        if target not in changes:
            votes.append(_vote(name, None, f"{target // 60}m · {gap}"))
            continue
        elapsed, move = changes[target]
        cap = rules.rise_pct * (0.2 if target == 300 else 0.4)
        votes.append(_vote(name, 0 < move <= cap,
                           f"{elapsed:.0f}s change {_reading(move, cap, '+.3g')}% (above 0%, max {cap:g}%)",
                           round(grade * target / elapsed)))
    return _tally(votes, spread)
