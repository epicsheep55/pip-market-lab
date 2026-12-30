"""Public watch lists for established markets. No wallet, broker, or order dependency.

Each category owns its own history, ranked ballot and prospective observations.
A pass is a research flag. It can only enter the price observation log.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass

from agents.spot_panel import AGENTS, evaluate, observed_moves
from data.spot_teams import MANDATES, TEAM_IDS, TITLES, team_for

EXPIRY = 120
CYCLE = 65
TRACK_ONLY = frozenset(("other", "stable"))
MAJORS = ("BTC", "ETH", "SOL", "BNB", "XRP")
CENTRAL = frozenset(("MARKET_RISK", "LIQUIDITY_DATA"))
PASS = 10
LEGS = 12
DAY = 86400
MARK_DEADLINE = 1080  # Seconds after the decision, inclusive.
MARK_COST = .002  # Illustrative deduction from the later bid, independent of any account.
REFERENCE_SIZE = .82  # For a minimum-notional comparison only, never a sizing instruction.


def finite(n):
    return type(n) in (int, float) and math.isfinite(n)


def _sane(s, now):
    """Protect the grouping and JSON projection as well as the network boundary."""
    try:
        numeric = s.price, s.bid, s.ask, s.high, s.low, s.vwap, s.volume, s.bid_usd, s.ask_usd
        return (isinstance(s.base, str) and 1 <= len(s.base) <= 32 and s.base.isalnum()
                and s.quote in ("USDC", "USDT") and s.base != s.quote and s.symbol == s.base + s.quote
                and all(finite(x) and 0 < x < 1e30 for x in numeric)
                and s.price >= 1e-32 and s.low <= s.price <= s.high and s.low <= s.vwap <= s.high
                and s.bid < s.ask and finite(s.pct24) and -100 < s.pct24 <= 1e32
                and type(s.trades) is int and s.trades >= 1 and finite(s.at) and 0 <= now - s.at <= EXPIRY
                and (s.minimum is None or finite(s.minimum) and 0 < s.minimum < 1e20))
    except (AttributeError, ValueError, TypeError, OverflowError):
        return False


def _mark_quote(quotes, symbol, now):
    q = quotes.get(symbol)
    if _sane(q, now) and q.symbol == symbol and 1e-20 <= q.bid < q.ask < 1e20:
        return q
    return None


def _checked(panel):
    """A partial or inconsistent panel never qualifies as a research signal."""
    v = panel["votes"]
    if (not isinstance(v, list) or len(v) != LEGS or
            not all(isinstance(row, dict) and set(row) == {"agent", "vote", "confidence", "reason"}
                    and isinstance(row["agent"], str) and 0 < len(row["agent"]) <= 40
                    and row["vote"] in ("YES", "NO", "WAIT")
                    and finite(row["confidence"]) and 0 <= row["confidence"] <= 100
                    and isinstance(row["reason"], str) and 0 < len(row["reason"]) <= 420 for row in v)):
        raise ValueError("Incomplete panel")
    names = {x["agent"] for x in v}
    ok = {x["agent"] for x in v if x["vote"] == "YES"}
    waiting = sum(x["vote"] == "WAIT" for x in v)
    if (type(panel["yes"]) is not int or type(panel["waiting"]) is not int
            or names != set(AGENTS) or not CENTRAL <= names or panel["yes"] != len(ok)
            or panel["waiting"] != waiting or not isinstance(panel["vetoes"], (list, tuple))):
        raise ValueError("Inconsistent tally")
    return (len(ok) >= PASS and not waiting and CENTRAL <= ok and not panel["vetoes"]
            and panel["passed"] is True)


def score(row):
    """Tie breaks are observable. No enthusiasm bonus for extreme percentage gains."""
    return (not row["passed"], bool(row["vetoes"]), -row["yes"], row["waiting"],
            -row["volume"], row["symbol"])


@dataclass(frozen=True, slots=True)
class Cue:
    symbol: str
    at: float
    ask: float
    yes: int
    bid: float | None = None
    read_at: float | None = None
    btc_ask: float | None = None
    btc_bid: float | None = None
    minimum: float | None = None

    def valid(self, now):
        return (isinstance(self.symbol, str) and self.symbol.isascii() and self.symbol.isalnum()
                and self.symbol == self.symbol.upper() and 5 <= len(self.symbol) <= 36
                and self.symbol.endswith(("USDT", "USDC"))
                and finite(self.at) and now - DAY <= self.at <= now
                and finite(self.ask) and 1e-20 <= self.ask < 1e20
                and type(self.yes) is int and PASS <= self.yes <= LEGS
                and (self.minimum is None or finite(self.minimum) and 0 < self.minimum < 1e20)
                and (self.btc_ask is None or finite(self.btc_ask) and 1e-20 <= self.btc_ask < 1e20)
                and (self.btc_bid is None or self.btc_ask is not None and self.bid is not None
                     and finite(self.btc_bid) and 1e-20 <= self.btc_bid < 1e20)
                and ((self.bid is None and self.read_at is None)
                     or finite(self.bid) and 1e-20 <= self.bid < 1e20 and finite(self.read_at)
                     and self.at + 900 <= self.read_at <= min(now, self.at + MARK_DEADLINE)))

    def summary(self, now):
        change = None if self.bid is None else 100 * ((1 - MARK_COST) * self.bid / self.ask - 1)
        benchmark = None if self.btc_bid is None else 100 * ((1 - MARK_COST) * self.btc_bid / self.btc_ask - 1)
        return {"symbol": self.symbol, "at": self.at, "yes": self.yes, "mark": self.read_at,
                "ask": self.ask, "bid": self.bid, "change": change,
                "minimum": self.minimum, "btc": benchmark, "edge": None if benchmark is None else change - benchmark,
                "state": "measured" if self.bid is not None else "missing" if now > self.at + MARK_DEADLINE else "waiting"}


class Team:
    def __init__(self, key):
        if key not in TEAM_IDS:
            raise ValueError("Unknown team")
        self.key = key
        self.history = {}
        self.cues = []
        self.rounds = 0

    def _track(self, quotes, leaders, benchmarks, now):
        # One live leader observation per team per 20 minutes. Record no simulated money.
        self.cues = [c for c in self.cues if c.valid(now)]
        if self.cues:
            last = self.cues[-1]
            q = _mark_quote(quotes, last.symbol, now)
            if (last.bid is None and q is not None and 900 <= q.at - last.at <= MARK_DEADLINE
                    and now <= last.at + MARK_DEADLINE):
                ref = _mark_quote(benchmarks, "BTC" + q.quote, now)
                # No look-ahead or cherry picking a better synchronized reference.
                match = (last.btc_ask is not None and ref is not None
                         and 900 <= ref.at - last.at <= MARK_DEADLINE and abs(ref.at - q.at) <= 30)
                self.cues[-1] = Cue(last.symbol, last.at, last.ask, last.yes, q.bid, q.at,
                                    last.btc_ask, ref.bid if match else None, last.minimum)
        if leaders and leaders[0]["passed"] and self.key not in TRACK_ONLY:
            p = leaders[0]
            # Use the decision time, never backdate a flag to the quote timestamp.
            if not self.cues or now - self.cues[-1].at >= 1200:
                ref = _mark_quote(benchmarks, "BTC" + p["quote"], now)
                aligned = ref is not None and abs(ref.at - p["at"]) <= 30
                offer = Cue(p["symbol"], now, p["ask"], p["yes"],
                            btc_ask=ref.ask if aligned else None, minimum=p["min_order"])
                if offer.valid(now):
                    self.cues.append(offer)
        events = [c.summary(now) for c in self.cues]
        done = [x["change"] for x in events if x["state"] == "measured"]
        return {"flags": len(events), "measured": len(done), "above": sum(r > 0 for r in done),
                "pending": sum(x["state"] == "waiting" for x in events),
                "missed": sum(x["state"] == "missing" for x in events),
                "mean": sum(done) / len(done) if done else None,
                "recent": events[::-1]}

    def review(self, selected, quotes, benchmarks, now):
        # History stays with the exact symbol, including the quote currency.
        latest = {}
        for s in quotes.values():
            prior = self.history.get(s.symbol, ())
            if prior and (s.at < prior[-1][0] or s.at == prior[-1][0] and s.price != prior[-1][1]):
                continue
            series = tuple(x for x in prior if s.at - 2400 <= x[0] < s.at)
            latest[s.symbol] = (*series[-43:], (s.at, s.price))
        rows = []
        faults = 0
        keep = Counter()
        for s in selected:
            try:
                btc = benchmarks.get("BTC" + s.quote) if self.key not in TRACK_ONLY else None
                history = latest[s.symbol][:-1]
                if self.key in TRACK_ONLY:
                    p = dict(votes=[], waiting=0, yes=0, vetoes=[], blocked=["Price tracking only"])
                    passed = False
                else:
                    p = evaluate(s, self.key, btc, history, now)
                    passed = _checked(p)
                short, long = observed_moves(history, s)
                rows.append(dict(
                    base=s.base, symbol=s.symbol, quote=s.quote, at=s.at, price=s.price, pct24=s.pct24,
                    volume=s.volume, trades=s.trades, min_order=s.minimum,
                    bid=s.bid, ask=s.ask, high=s.high, low=s.low, vwap=s.vwap,
                    bid_size=s.bid_usd, ask_size=s.ask_usd, team=self.key,
                    pct5=short, pct15=long,
                    trail=[round(100 * (v / latest[s.symbol][0][1] - 1), 6)
                           for _, v in latest[s.symbol]],
                    spread=round(20000 * (s.ask - s.bid) / (s.bid + s.ask), 4),
                    votes=p["votes"], yes=p["yes"], vetoes=list(p["vetoes"]), waiting=p["waiting"],
                    blocked=list(p["blocked"])[:3], passed=passed,
                    valid_until=min(s.at, btc.at if btc else s.at) + EXPIRY))
                keep.update(x["agent"] for x in p["votes"] if x["vote"] == "NO")
            except (ArithmeticError, AttributeError, KeyError, ValueError, TypeError, IndexError):
                faults += 1
        rows.sort(key=score)
        self.history = latest
        self.rounds += 1
        marks = self._track({symbol: quotes[symbol] for symbol in latest}, rows, benchmarks, now)
        return dict(key=self.key, title=TITLES[self.key], mission=MANDATES[self.key], rounds=self.rounds,
                    count=len(rows), flagged=sum(r["passed"] for r in rows),
                    evaluated=sum(len(r["votes"]) for r in rows),
                    warm=sum(any(v["vote"] == "WAIT" and v["agent"] in ("CHANGE_5M", "CHANGE_15M")
                                 for v in r["votes"]) and r["waiting"] <= 2 for r in rows),
                    lead=rows[0]["symbol"] if rows else None, faults=faults,
                    tracking=self.key in TRACK_ONLY, blockers=keep.most_common(3),
                    marks=marks, rows=rows)


class Research:
    def __init__(self):
        self.teams = {k: Team(k) for k in TEAM_IDS}
        self.sequence = 0
        self.started = None
        self.last = None
        self._last_quotes = {}
        self._read_at = None

    def review(self, spots, now, executor=None):
        if (not finite(now) or self.last is not None and now <= self.last
                or self._read_at is not None and now < self._read_at):
            raise ValueError("Clock changed")
        usable = [s for s in spots if _sane(s, now)]
        duplicate = Counter(s.symbol for s in usable)
        groups = defaultdict(dict)
        bases = defaultdict(dict)
        # Validate every pair before worker dispatch, including non-leading pairs
        # and the BTC references shared by all teams. Keep the ordering guard
        # across missing packets without extending the momentum history.
        seen = {k: v for k, v in self._last_quotes.items() if now - v[0] <= EXPIRY}
        # Include every field influencing a vote, tie break, or cost comparison.
        # Reduce the packet before remembering it. Even a failed, permuted batch
        # must quarantine a contradictory timestamp until a newer quote arrives.
        latest = {}
        for s in usable:
            current = (s.at, s.price, s.bid, s.ask, s.bid_usd, s.ask_usd, s.pct24,
                       s.volume, s.trades, s.high, s.low, s.vwap, s.minimum)
            previous = latest.get(s.symbol, seen.get(s.symbol))
            if previous and s.at < previous[0]:
                continue
            if previous and s.at == previous[0] and current != previous:
                current = (s.at,)
            latest[s.symbol] = current
        seen.update(latest)
        self._last_quotes = seen
        self._read_at = now
        for symbol, record in latest.items():
            if len(record) == 1:
                # Disputed observations cannot later support a momentum vote,
                # even if the entire poll fails. Never rewrite a past mark.
                for team in self.teams.values():
                    team.history.pop(symbol, None)
        for s in usable:
            current = latest.get(s.symbol, ())
            if duplicate[s.symbol] != 1 or len(current) <= 1:
                continue
            groups[team_for(s.base)][s.symbol] = s
            bases[s.base][s.symbol] = s
        if not bases:
            raise ValueError("No fresh markets")
        # Keep one row per asset. Prefer the active pair with greater turnover.
        # Minima are for the selected quote only. No inference about other venues.
        primary = {base: max(by_sym.values(), key=lambda s: (s.volume, s.quote == "USDC"))
                   for base, by_sym in bases.items()}
        all_quotes = {s.symbol:s for by_sym in bases.values() for s in by_sym.values()}
        selected = defaultdict(list)
        for s in primary.values():
            selected[team_for(s.base)].append(s)
        jobs = {}
        # A failed group or a wholly failed review must not advance prices,
        # fill pending observations or use up a round in the next report.
        pending = {key: copy(team) for key, team in self.teams.items()}
        for team in pending.values():
            team.cues = team.cues.copy()
            team.history = team.history.copy()
        def run(key):
            result = pending[key].review(selected[key], groups[key], bases.get("BTC", {}), now)
            if selected[key] and not result["rows"]:
                raise ValueError("No valid category panel")
            return result
        if executor is not None:
            jobs = {k: executor.submit(run, k) for k in TEAM_IDS}
        summaries = []
        for key in TEAM_IDS:
            try:
                summaries.append(jobs[key].result() if jobs else run(key))
            except Exception:
                # A failure is scoped to this one category and visibly marked.
                summaries.append(dict(key=key, title=TITLES[key], mission=MANDATES[key], rounds=0,
                    count=0, flagged=0, evaluated=0, warm=0, faults=len(selected[key]), lead=None,
                    tracking=key in TRACK_ONLY, blockers=[], marks=None, rows=[], error=True))
        all_rows = [x for t in summaries for x in t["rows"]]
        if not all_rows:
            raise ValueError("All market evaluations unavailable")
        for result in summaries:
            if not result.get("error"):
                key = result["key"]
                previous, current = self.teams[key], pending[key]
                previous.history, previous.cues, previous.rounds = current.history, current.cues, current.rounds
        if self.started is None:
            self.started = now
        self.last = now
        self.sequence += 1
        return dict(research=True, trading=False, as_of=now, started=self.started, cycle=self.sequence,
                    fresh_for=EXPIRY, raw_pairs=len(spots), pairs=len(all_quotes), coins=len(all_rows),
                    omissions=len(spots) - len(all_quotes), panels=sum(t["evaluated"] for t in summaries),
                    flagged=sum(t["flagged"] for t in summaries), faults=sum(t["faults"] for t in summaries),
                    above_min=sum(s["min_order"] is not None and s["min_order"]>REFERENCE_SIZE for s in all_rows),
                    unknown_min=sum(s["min_order"] is None for s in all_rows),
                    ticket=REFERENCE_SIZE, deduction=MARK_COST, teams=summaries)
