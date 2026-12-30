"""PIP-286. Exact, offline accounts for a validated, immutable PIP-236 history."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction as F

SLOTS = tuple(f"{2*n:02d}40" for n in range(12))
ARMS = ("broad", "core", "liquid")
MODES = ("carry", "reset", "hold", "reserve", "matched")
COSTS = (20, 50)
INITIAL = F(3100)
BUFFER = F(600)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def money(x):
    if x is None:
        return None
    require(isinstance(x, (F, int)), "rational money only")
    micro = round(x * 1_000_000)
    return ("-" if micro < 0 else "") + "%d.%06d" % divmod(abs(micro), 1_000_000)


def ordered(ids):
    return sorted(ids, key=int)


@dataclass(frozen=True)
class Mark:
    label: tuple
    price: F


@dataclass(frozen=True)
class Frame:
    slot: str
    picks: dict
    marks: dict
    state: str


def prepare(history):
    """The source gate has independently verified the lists. Rebuild valid exit marks."""
    require(tuple(history["slots"]) == SLOTS, "wrong scheduled slots")
    result = []
    for slot, visit in zip(SLOTS, history["visits"], strict=True):
        if visit is None:
            result.append(Frame(slot, {}, {}, "absent"))
            continue
        require(visit["slot"] == slot and visit["status"] in ("complete", "unknown"), "visit")
        if visit["status"] != "complete":
            result.append(Frame(slot, {}, {}, "unknown"))
            continue
        require(visit.get("halted") is None, "complete halt")
        rows = visit["rows"]
        count = Counter(r["id"] for r in rows)
        ranks = Counter(r["rank"] for r in rows)
        aliases = defaultdict(set)
        for r in rows:
            if r["id"] and r["symbol"]:
                aliases[r["symbol"]].add(r["id"])
        marks = {}
        for r in rows:
            i, symbol, slug, rank = (r[k] for k in ("id", "symbol", "slug", "rank"))
            if not (i and symbol and slug and rank and r["active"] and count[i] == 1
                    and ranks[rank] == 1 and len(aliases[symbol]) == 1 and r["price"]):
                continue
            price = F(r["price"])
            if price > 0:
                marks[i] = Mark((symbol, slug), price)
        picks = visit["screen"]["picks"]
        require(picks.keys() == set(ARMS), "list keys")
        for names in picks.values():
            require(len(set(names)) == len(names) <= 5 and set(names) <= marks.keys(), "bad picks")
        result.append(Frame(slot, picks, marks, "complete"))
    return result


def coverage(frames, arm):
    """Count scheduled decision cells and observable marks even if a book is withheld."""
    counts = Counter()
    distinct, all_ids, repeated_ids = set(), set(), set()
    legs = []
    for index, (frame, future) in enumerate(zip(frames, frames[1:])):
        known = arm in frame.picks
        ids = frame.picks.get(arm, [])
        if known:
            counts["known_decisions"] += 1
            counts["selected_cells"] += len(ids)
            counts["idle_cells"] += 5 - len(ids)
            distinct.add(frozenset(ids))
            all_ids.update(ids)
        item = dict(start=frame.slot, stop=future.slot, targets=ids if known else None,
                    added=None, removed=None, retained=None, exits={})
        if index and known and arm in frames[index - 1].picks:
            previous = frames[index - 1].picks[arm]
            new, old = set(ids), set(previous)
            overlap = new & old
            item.update(added=ordered(new-old), removed=ordered(old-new), retained=ordered(overlap))
            counts["comparisons"] += 1
            counts["changed_sets"] += int(new != old)
            counts["reorders_only"] += int(new == old and previous != ids)
            counts["overlap_reviews"] += int(bool(overlap))
            counts["repeated_cells"] += len(overlap)
            counts["incoming_cells"] += len(new-old)
            counts["outgoing_cells"] += len(old-new)
            repeated_ids.update(overlap)
        for i in ids:
            status = ("unknown" if arm not in future.picks else
                      "missing" if i not in future.marks else
                      "changed" if frame.marks[i].label != future.marks[i].label else "priced")
            item["exits"][i] = status
            counts[status] += 1
        legs.append(item)
    keys = ("known_decisions selected_cells idle_cells comparisons changed_sets reorders_only "
            "overlap_reviews repeated_cells incoming_cells outgoing_cells priced missing changed unknown")
    data = {key: counts[key] for key in keys.split()}
    data.update(distinct_sets=len(distinct), distinct_ids=len(all_ids), distinct_repeated_ids=len(repeated_ids),
                unknown_visits=[v.slot for v in frames if arm not in v.picks],
                unknown_decisions=11 - counts["known_decisions"], legs=legs)
    require(sum(counts[k] for k in ("priced","missing","changed","unknown")) == counts["selected_cells"],
            "coverage reconciliation")
    return data


@dataclass(frozen=True)
class Lot:
    label: tuple
    units: F
    debit: F
    opened: str


class Book:
    """One self-financed alternative. Quantities never round within the model."""
    def __init__(self, mode, bp):
        require(mode in MODES and bp in COSTS, "unknown account")
        self.mode = mode
        self.fee = F(bp, 10_000)
        self.reserve = BUFFER if mode in ("reserve", "matched") else F(0)
        self.cash = INITIAL - self.reserve
        self.positions = {}
        self.last = {}
        self.gross = self.turnover = F(0)
        self.buys = self.sales = self.repeats = 0
        self.realized = defaultdict(F)
        self.history = []
        self.exposures = []
        self.failed = None

    @property
    def charges(self):
        return self.turnover * self.fee

    @property
    def end(self):
        return self.cash + self.reserve if self.failed is None else None

    def fail(self, frame, state, **details):
        self.failed = dict(state=state, slot=frame.slot, end=None, net=None)
        self.history.append(dict(slot=frame.slot, failure=state, **details))

    def sell(self, i, mark):
        lot = self.positions.pop(i)
        value = lot.units * mark.price
        credit = value * (1-self.fee)
        self.cash += credit
        self.realized[i] += credit - lot.debit
        self.turnover += value
        self.sales += 1
        return dict(id=i, opened=lot.opened, units=str(lot.units), credit=money(credit),
                    charge=money(value*self.fee), realized=money(credit - lot.debit))

    def buy(self, i, mark, slot, debit):
        require(i not in self.positions and 0 < debit <= self.cash, "unfunded purchase")
        value = debit / (1+self.fee)
        units = value / mark.price
        self.positions[i] = Lot(mark.label, units, debit, slot)
        self.cash -= debit
        self.turnover += value
        self.buys += 1
        return dict(id=i, units=str(units), all_in=money(debit), charge=money(value*self.fee))

    def step(self, frame, arm, omit=None):
        if arm not in frame.picks:
            return self.fail(frame, "unknown", visit=frame.state)
        marks = frame.marks
        old = set(self.positions)
        missing = old - marks.keys()
        changed = {i for i in old - missing if self.positions[i].label != marks[i].label}
        if missing or changed:
            return self.fail(frame, "missing" if missing else "changed",
                             missing=ordered(missing), changed=ordered(changed))
        if frame.slot == SLOTS[-1]:
            target = set()
        elif self.mode == "hold" and frame.slot != SLOTS[0]:
            target = old
        else:
            target = set(frame.picks[arm]) - {omit}
        retained = old & target
        renewing = self.mode in ("reset", "matched")
        renew = retained if renewing else set()
        frozen = {i:self.positions[i].units for i in retained}
        extra = (2*self.fee * sum((frozen[i]*marks[i].price for i in retained), F(0))
                 if self.mode == "matched" else F(0))
        if extra > self.reserve:
            return self.fail(frame, "shortfall", available=money(self.reserve), required=money(extra))
        self.gross += sum(self.positions[i].units * (marks[i].price - self.last[i]) for i in old)
        # All liquidations precede any purchase. Renewal fees are paid only by the separate buffer.
        sold = [self.sell(i, marks[i]) for i in ordered((old-target) | renew)]
        self.repeats += len(renew)
        self.reserve -= extra
        self.cash += extra
        bought = []
        if self.mode == "matched":
            for i in ordered(renew):
                debit = frozen[i] * marks[i].price * (1+self.fee)
                bought.append(self.buy(i, marks[i], frame.slot, debit))
        vacancies = 5 - len(self.positions)
        require(vacancies or self.cash == 0, "idle remainder with no vacancy")
        budget = self.cash / vacancies if vacancies else F(0)
        for i in ordered(target - self.positions.keys()):
            bought.append(self.buy(i, marks[i], frame.slot, budget))
        require(self.positions.keys() == target and self.reserve >= 0 and self.cash >= 0, "financing")
        if self.mode != "reset":
            require(all(self.positions[i].units == frozen[i] for i in retained), "quantity changed")
        self.last = {i:marks[i].price for i in target}
        quantities = {i:self.positions[i].units for i in ordered(target)}
        notionals = {i:q*self.last[i] for i,q in quantities.items()}
        assets = sum(notionals.values(), F(0))
        nav = self.cash + self.reserve + assets
        require(nav == INITIAL + self.gross - self.charges and nav > 0, "wealth reconciliation")
        self.exposures.append((quantities, {i:v/nav for i,v in notionals.items()}, self.cash, self.reserve))
        self.history.append(dict(slot=frame.slot, sold=sold, bought=bought, renewed=ordered(renew),
                                 retained_without_sale=ordered(retained-renew), idle_cash=money(self.cash),
                                 reserve=money(self.reserve), extra_charges=money(extra),
                                 held_reference_value=money(assets), marked_total=money(nav)))

    def summary(self):
        if self.failed:
            return self.failed
        require(not self.positions and self.buys == self.sales and len(self.history) == len(SLOTS),
                "incomplete liquidation")
        net = self.end - INITIAL
        require(net == self.gross - self.charges == sum(self.realized.values(), F(0)), "sale reconciliation")
        return dict(state="complete", end=money(self.end), net=money(net), gross=money(self.gross),
                    charges=money(self.charges), turnover=money(self.turnover), buys=self.buys,
                    sales=self.sales, repeats=self.repeats,
                    by_id={i:money(self.realized[i]) for i in ordered(self.realized)})


def run(frames, arm, mode, bp, omit=None):
    account = Book(mode, bp)
    for frame in frames:
        account.step(frame, arm, omit)
        if account.failed:
            break
    account.summary()
    return account


def peak_weight_gap(carry, reset):
    count = reviews = 0
    peak = F(0)
    worst = None
    for slot, a, b in zip(SLOTS, carry.exposures, reset.exposures, strict=True):
        aq, aw, _, _ = a
        bq, bw, _, _ = b
        require(aq.keys() == bq.keys(), "different targets")
        changed = sum(aq[i] != bq[i] for i in aq)
        count += changed
        reviews += int(changed > 0)
        for i in ordered(aq):
            gap = abs(aw[i] - bw[i])
            if gap > peak:
                peak, worst = gap, dict(slot=slot, id=i)
    return dict(different_units=count, reviews_with_different_units=reviews,
                maximum_weight_gap_percentage_points=money(100*peak), maximum_at=worst)


def isolation(reserve, matched):
    for index, (aq, _, ac, ar) in enumerate(reserve.exposures):
        if index >= len(matched.exposures):
            break
        bq, _, bc, br = matched.exposures[index]
        require(aq == bq and ac == bc and ar == BUFFER and 0 <= br <= BUFFER, "reserve paths diverged")
    if reserve.failed or matched.failed:
        return dict(difference=None, extra_charges=None, reserve_left=None)
    delta = reserve.end - matched.end
    require(reserve.gross == matched.gross and delta == matched.charges - reserve.charges
            == BUFFER - matched.reserve >= 0, "charge isolation")
    return dict(difference=money(delta), extra_charges=money(matched.charges-reserve.charges),
                reserve_left=money(matched.reserve))


def assess(frames, arm, bp, cases, repeated):
    c, r, h = (cases[key] for key in ("carry","reset","hold"))
    pair = isolation(cases["reserve"], cases["matched"])
    data = dict(matched_control=pair, verdict="unknown", net_advantage=None,
                gross_difference=None, charges_saved=None, turnover_saved=None, drift=None,
                beats_cash=None, beats_hold=None, best=None, worst=None, deletion=None)
    if c.failed or r.failed:
        return data
    require(r.repeats == repeated == r.sales-c.sales, "repeat count")
    delta = c.end - r.end
    require(delta == c.gross-r.gross + (r.charges-c.charges), "decomposition")
    outcome = ("uninformative" if not repeated else "advantage"
               if c.turnover < r.turnover and delta > 0 else "no advantage")
    data.update(verdict=outcome, net_advantage=money(delta), gross_difference=money(c.gross-r.gross),
                charges_saved=money(r.charges-c.charges), turnover_saved=money(r.turnover-c.turnover),
                drift=peak_weight_gap(c,r), beats_cash=c.end > INITIAL,
                beats_hold=None if h.failed else c.end > h.end)
    if c.realized:
        best = min(c.realized, key=lambda i:(-c.realized[i], int(i)))
        worst = min(c.realized, key=lambda i:(c.realized[i], int(i)))
        data.update(best=dict(id=best, value=money(c.realized[best])),
                    worst=dict(id=worst, value=money(c.realized[worst])))
        omit = best if c.realized[best] > 0 else None
    else:
        omit = None
    replay = {key:run(frames,arm,key,bp,omit) for key in ("carry","reset","hold")}
    data["deletion"] = dict(omitted=omit, cases={k:b.summary() for k,b in replay.items()},
                            beats_cash=None if replay["carry"].failed else replay["carry"].end > INITIAL)
    return data


def study(history):
    frames = prepare(history)
    out = {k:{} for k in ("summary", "effects", "coverage", "ledgers")}
    for arm in ARMS:
        cov = coverage(frames, arm)
        out["coverage"][arm] = cov
        for k in ("summary","effects","ledgers"):
            out[k][arm] = {}
        for bp in COSTS:
            cases = {k:run(frames,arm,k,bp) for k in MODES}
            out["summary"][arm][str(bp)] = {k:b.summary() for k,b in cases.items()}
            out["ledgers"][arm][str(bp)] = {k:b.history for k,b in cases.items()}
            out["effects"][arm][str(bp)] = assess(frames,arm,bp,cases,cov["repeated_cells"])
    return out
