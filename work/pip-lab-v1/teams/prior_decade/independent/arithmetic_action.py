"""Independent reconstruction of the prior decade plan using exact rational dollars."""

from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction as F

SEED = F(40_000)
GAIN = F(48_000)
FEES = (F(1, 2000), F(1, 500))


def end_session(year):
    # December 31 is an ordinary session when it falls on a weekday in this span.
    session = date(year, 12, 31)
    while session.weekday() >= 5:
        session -= timedelta(days=1)
    return session


def timely(year, published, observed):
    publication = date.fromisoformat(published)
    observation = date.fromisoformat(observed) if observed else publication
    return (date(year, 12, 1) <= observation <= publication <= date(year, 12, 29)
            and publication < end_session(year))


@dataclass(frozen=True)
class Position:
    label: str
    factor: F
    forced_cash: F = F(0)
    exits: int = 1

    def rank_factor(self, allocation, fee):
        return self.factor if allocation >= 26 + 25 * fee else F(1)

    def proceeds(self, allocation, fee):
        assert 0 <= self.forced_cash <= self.factor
        assert self.exits >= 0 and (self.exits > 0 or self.forced_cash == self.factor)
        if allocation < 26 + 25 * fee:
            return allocation
        # Derive the entry expense directly from dollars available.
        expense = (1 + allocation * fee) / (1 + fee)
        deployed = allocation - expense
        assert deployed + 1 + deployed * fee == allocation
        liquidation = deployed * (self.factor - self.forced_cash)
        return deployed * self.factor - self.exits - liquidation * fee


def run_year(capital, fee, picks, omit=None):
    allocation = capital / len(picks)
    return sum(allocation if p.label == omit else p.proceeds(allocation, fee)
               for p in picks)


def simulate(universe, market, fee):
    """Always record fresh controls. Reset all paths at every cohort gap."""
    after = None
    last_hit = None
    rows = {}
    history = {}
    for year, picks in sorted(universe.items()):
        assert len(picks) == 3
        available = [p for p in picks if p is not None]
        assert len(set(p.label for p in available)) == len(available)
        known = sum((p.proceeds(SEED / 3, fee) for p in available), F(0))
        control = market[year].proceeds(SEED, fee)
        row = dict(priced=len(available), known=known, cash=SEED, index=control)
        rows[year] = row
        if len(available) < 3:
            row.update(missing_needed=max(0, SEED + GAIN - known))
            after = None
            last_hit = None
            continue
        if after != year - 1:
            start, whole, stress, index = year, SEED, SEED, SEED
        def strongest(balance):
            return min(available, key=lambda p: (-p.rank_factor(balance/3, fee), p.label)).label
        winner = strongest(SEED)
        hit = known >= SEED + GAIN
        row.update(end=known, omit=winner, stressed=run_year(SEED, fee, picks, winner),
                   gain=known-SEED, spread=known-control, success=hit,
                   repeat=hit and last_hit == year-1)
        last_hit = year if hit else None
        previous, previous_stress, previous_index = whole, stress, index
        whole = run_year(whole, fee, picks)
        stress = run_year(stress, fee, picks, strongest(stress))
        index = market[year].proceeds(index, fee)
        target = SEED + (year - start + 1) * GAIN
        history[year] = dict(first=start, opening=previous, end=whole, index=index,
                             stressed=stress, target=target, cash=SEED,
                             success=whole >= target, annual_gain=whole-previous,
                             index_opening=previous_index, stressed_opening=previous_stress)
        after = year
    return rows, history
