"""Independent synthetic oracle for fixed two-start attention comparisons.

Normalized fixtures contain already-published leaders, with sale evidence in a
separate stream. No feed, file discovery, original scoring or order functions.
Input contracts are explained in README.md. All return numbers use percentage
points, and all comparisons use exact rational values except one simulation tie.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction as Q
from math import lcm
import json
import random
import re
import sys

TEAMS = ("majors", "networks", "scaling", "defi", "ai", "infrastructure",
         "gaming", "payments", "memes")
QUOTES = ("USDT", "USDC")
SEED = 17281
DRAWS = 10_000
MAX_FRAME_BYTES = 65_536
ZERO = Q(0)
START_MS = 1798326000000
STEP_MS = 1200000


class Invalid(ValueError):
    """The observation cannot be certified under the fixture schema."""


def require(test, reason):
    if not test:
        raise Invalid(reason)


def slot_ok(i):
    return type(i) is int and 7 <= i <= 60


def scheduled_ms(i):
    require(slot_ok(i), "slot")
    return START_MS + (i - 7) * STEP_MS


def _object(items):
    out = {}
    for key, value in items:
        require(key not in out, "duplicate_json_key")
        out[key] = value
    return out


def _decimal(token):
    # Synthetic resource limits are independent of published tick precision.
    require(len(token) <= 128, "numeric_length")
    value = Decimal(token)
    require(value.is_finite() and abs(value.as_tuple().exponent) <= 1000, "numeric_range")
    return value


def _integer(token):
    require(len(token) <= 128, "integer_length")
    return int(token)


def _bad_number(_):
    raise Invalid("nonfinite")


def decode(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_FRAME_BYTES, "frame")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                          parse_float=_decimal, parse_int=_integer,
                          parse_constant=_bad_number)
    except (UnicodeError, json.JSONDecodeError, InvalidOperation, RecursionError):
        raise Invalid("syntax") from None


def price(x):
    require(type(x) in (int, Decimal) and x > 0, "price")
    return Q(x)


def shape(x, *keys):
    require(type(x) is dict and set(x) == set(keys), "schema")


@dataclass(frozen=True, slots=True)
class Decision:
    slot: int
    payload: bytes


@dataclass(frozen=True, slots=True)
class Sale:
    slot: int
    team: str
    payload: bytes


@dataclass(frozen=True, slots=True)
class Leader:
    team: str
    base: str
    quote: str
    ask: Q


@dataclass(frozen=True, slots=True)
class Observation:
    slot: int
    issue: str | None
    leaders: tuple[Leader, ...]


def read_decision(frame):
    obj = decode(frame.payload)
    shape(obj, "start", "teams")
    require(slot_ok(obj["start"]) and obj["start"] == frame.slot, "start_identity")
    teams = obj["teams"]
    shape(teams, *TEAMS)
    result = []
    bases = set()
    for team in TEAMS:
        record = teams[team]
        if type(record) is dict and record == {"state": "empty"}:
            continue
        shape(record, "state", "base", "quote", "ask")
        require(record["state"] == "leader", "team_status")
        base, quote = record["base"], record["quote"]
        require(type(base) is str and re.fullmatch(r"[A-Z0-9]{1,32}", base), "base")
        require(type(quote) is str and quote in QUOTES, "quote")
        require(base not in bases, "duplicate_base")
        bases.add(base)
        result.append(Leader(team, base, quote, price(record["ask"])))
    return tuple(result)


def read_sale(frame, leader):
    obj = decode(frame.payload)
    shape(obj, "start", "team", "base", "quote", "bid")
    require(slot_ok(obj["start"]) and obj["start"] == frame.slot and
            obj["team"] == frame.team == leader.team and
            obj["base"] == leader.base and obj["quote"] == leader.quote, "sale_identity")
    require(obj["bid"] is not None, "no_bid")
    return price(obj["bid"])


@dataclass(frozen=True, slots=True)
class Pick:
    leader: Leader
    matches: tuple[tuple[int, str], ...]
    bid: Q | None
    issue: str | None

    @property
    def repeat(self):
        return bool(self.matches)

    @property
    def switched(self):
        return any(q != self.leader.quote for _, q in self.matches)

    @property
    def net(self):
        if self.bid is None:
            return None
        return 100 * (Q(499, 500) * self.bid / self.leader.ask - 1)


@dataclass(frozen=True, slots=True)
class Score:
    slot: int
    state: str
    problems: tuple[tuple[int, str], ...]
    picks: tuple[Pick, ...]


@dataclass(frozen=True, slots=True)
class Audit:
    through: int
    observations: tuple[Observation, ...]
    scores: tuple[Score, ...]
    unmatched_sales: tuple[tuple[int, str, int], ...]


def run(decisions, sales, *, through):
    """Evaluate a closed prefix only. Bad decisions and bad sales never merge."""
    require(slot_ok(through), "horizon")
    inbox = defaultdict(list)
    marks = defaultdict(list)
    for frame in decisions:
        require(type(frame) is Decision and slot_ok(frame.slot)
                and frame.slot <= through, "unbound_decision")
        inbox[frame.slot].append(frame)
    for frame in sales:
        require(type(frame) is Sale and slot_ok(frame.slot) and frame.slot <= through
                and type(frame.team) is str and frame.team in TEAMS, "unbound_sale")
        marks[(frame.slot, frame.team)].append(frame)

    observations, scores = {}, []
    for i in range(7, through + 1):
        try:
            require(inbox[i], "missing")
            require(len(inbox[i]) == 1, "duplicate_slot")
            obs = Observation(i, None, read_decision(inbox[i][0]))
        except Invalid as e:
            obs = Observation(i, str(e), ())
        observations[i] = obs
        if i <= 8:
            continue
        window = [observations[j] for j in (i-2, i-1, i)]
        problems = tuple((item.slot, item.issue) for item in window if item.issue)
        if problems:
            scores.append(Score(i, "masked", problems, ()))
            continue
        if not obs.leaders:
            scores.append(Score(i, "empty", (), ()))
            continue
        picks = []
        for leader in obs.leaders:
            history = tuple((prior.slot, old.quote) for prior in window[:2]
                            for old in prior.leaders
                            if old.team == leader.team and old.base == leader.base)
            candidates = marks.pop((i, leader.team), [])
            try:
                require(candidates, "missing_sale")
                require(len(candidates) == 1, "duplicate_sale")
                bid = read_sale(candidates[0], leader)
                picks.append(Pick(leader, history, bid, None))
            except Invalid as e:
                picks.append(Pick(leader, history, None, str(e)))
        state = "unresolved" if any(x.issue for x in picks) else "complete"
        scores.append(Score(i, state, (), tuple(picks)))
    unused = tuple((s, name, len(records)) for (s, name), records in sorted(marks.items()))
    return Audit(through, tuple(observations.values()), tuple(scores), unused)


def avg(values):
    rows = tuple(values)
    return sum(rows, ZERO) / len(rows) if rows else None


@dataclass(frozen=True, slots=True)
class Result:
    slot: int
    picks: tuple[Pick, ...]
    original: Q
    skip: Q
    effect: Q
    random_expected: Q
    fresh_less_repeat: Q | None

    @property
    def omitted(self):
        return sum(x.repeat for x in self.picks)

    def baseline_without_credit(self, base):
        """Return the effect with this base's contribution zeroed. Never re-rank."""
        return -sum((x.net for x in self.picks
                     if x.repeat and x.leader.base != base), ZERO) / len(self.picks)


def results(audit):
    """Do not score any subset of an incomplete start."""
    for row in audit.scores:
        if row.state != "complete":
            continue
        chosen = row.picks
        k = len(chosen)
        all_net = avg(x.net for x in chosen)
        rep = tuple(x.net for x in chosen if x.repeat)
        fresh = tuple(x.net for x in chosen if not x.repeat)
        cash = sum(fresh, ZERO) / k
        effect = -sum(rep, ZERO) / k
        require(effect == cash - all_net, "return_identity")
        expected = -all_net * len(rep) / k
        contrast = avg(fresh) - avg(rep) if fresh and rep else None
        yield Result(row.slot, chosen, all_net, cash, effect, expected, contrast)


def sign_counts(xs):
    data = tuple(xs)
    return {"positive": sum(x > 0 for x in data),
            "zero": sum(x == 0 for x in data),
            "negative": sum(x < 0 for x in data)}


def cohorts(rows):
    return {"starts": len(rows), "original": avg(x.original for x in rows),
            "skip": avg(x.skip for x in rows), "effect": avg(x.effect for x in rows),
            "effect_signs": sign_counts(x.effect for x in rows),
            "original_signs": sign_counts(x.original for x in rows),
            "skip_signs": sign_counts(x.skip for x in rows)}


def describe(picks):
    return {"leaders": len(picks), "repeats": sum(x.repeat for x in picks),
            "quote_switches": sum(x.switched for x in picks),
            "bases": sorted({x.leader.base for x in picks}),
            "repeated_bases": sorted({x.leader.base for x in picks if x.repeat})}


def summarize(audit):
    rows = tuple(results(audit))
    all_picks = [x for t in audit.scores for x in t.picks]
    complete = [x for t in rows for x in t.picks]
    omitted = [x for x in complete if x.repeat]
    states = Counter(s.state for s in audit.scores)
    peak = max((s.effect for s in rows), default=None)
    best = [x.slot for x in rows if x.effect == peak]
    mixed = [x.fresh_less_repeat for x in rows if x.fresh_less_repeat is not None]
    return {
        "through": audit.through,
        "future": 60-audit.through,
        "scoring_slots": len(audit.scores),
        "states": {k: states[k] for k in ("complete","unresolved","empty","masked")},
        "eligible_history": describe(all_picks),
        "complete": describe(complete),
        "overall": cohorts(rows),
        "first_half": cohorts([x for x in rows if 9 <= x.slot <= 34]),
        "second_half": cohorts([x for x in rows if 35 <= x.slot <= 60]),
        "skipped_net_signs": sign_counts(x.net for x in omitted),
        "avoided_losses": sum(x.net < 0 for x in omitted),
        "missed_gains": sum(x.net > 0 for x in omitted),
        "best_slots": best,
        "drop_one_best": avg(x.effect for x in rows if x.slot != best[0]) if best else None,
        "zero_base": {b: avg(x.baseline_without_credit(b) for x in rows)
                      for b in sorted({p.leader.base for p in omitted})},
        "mixed_starts": len(mixed),
        "fresh_less_repeat": avg(mixed),
        "expected": avg(x.random_expected for x in rows),
        "over_expected": avg(x.effect - x.random_expected for x in rows),
    }


def simulate(audit):
    """Fixed reference sampler, CPython 3.12. Integer score units avoid float ties."""
    require(sys.implementation.name == "cpython" and sys.version_info[:2] == (3,12),
            "CPython 3.12 random.sample convention")
    rows = tuple(results(audit))
    if not rows:
        return {"starts":0, "draws":0, "strict":0, "ties":0, "at_least":None}
    payoff = [tuple(-p.net / len(s.picks) for p in s.picks) for s in rows]
    scale = lcm(*(v.denominator for row in payoff for v in row))
    cards = [(range(len(x)), s.omitted, tuple(int(v * scale) for v in x))
             for s, x in zip(rows, payoff)]
    actual = int(sum((s.effect for s in rows), ZERO) * scale)
    rng = random.Random(SEED)
    strict = ties = 0
    for _ in range(DRAWS):
        total = 0
        for deck, m, values in cards:
            # Call sample even when omitting zero or the whole start.
            for i in rng.sample(deck, m):
                total += values[i]
        delta = total - actual
        if abs(delta) * 10**12 <= scale * len(rows):
            ties += 1
        elif delta > 0:
            strict += 1
    return {"starts":len(rows), "draws":DRAWS, "strict":strict, "ties":ties,
            "at_least":Q(strict + ties, DRAWS)}
