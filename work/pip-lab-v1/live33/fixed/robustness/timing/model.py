"""Reduced fixed calendar model. Integer milliseconds. No client or real waits."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
GECKO = FIXED / "operator/trial01/data/gecko_window.py"
METHODS = "ABBA" "BAAB" "ABBA"
STEP, TOTAL, CAP, GAP = 30_000, 1_800_000, 20_000, 2125


@dataclass(frozen=True)
class Trace:
    n: int = 3
    discovery: int = 250         # longest of concurrent profiles and boosts
    listing: int = 250           # concurrent optional Gecko page
    dex: int = 250               # concurrent DEX quote chunks
    safety: int = 500            # concurrent eligible public reports
    marks: int = 250             # one mint and one shared Jupiter price in parallel
    migration: int = 250         # pending evidence in parallel
    macro: int = 250             # each of BTC then SOL
    tape: int = 250              # each admitted tape
    leg: int = 100
    review: int = 0              # one common post-queue validity check
    mint_age: int = 0            # larger of Date age and Age, at header
    price_age: int = 0
    sale_age: int = 0
    leg_429: int = 0             # assigned position, entry 1 only
    tape_429: int = 0            # separate quota challenge


class Pace:
    """Use the staged quota class only, with rational clock and no running event loop."""
    def __init__(self):
        self.ms = self.jump_due = self.jump_cool = self.gecko_cool = 0
        self.jup = []
        self.pages = []
        self.window = run_path(str(GECKO))["GeckoWindow"]()
        g = self.window.trade.__globals__
        for k in ("GAP", "WINDOW", "WAIT", "REDUCED_DISCOVERY", "BURST_WINDOW"):
            g[k] = Fraction(str(g[k]))
        g["asyncio"] = SimpleNamespace(sleep=self.advance)
        g["time"] = SimpleNamespace(monotonic=lambda: Fraction(self.ms, 1000))

    async def advance(self, duration):
        ms = Fraction(duration) * 1000 if isinstance(duration, Fraction) else Fraction(str(duration))*1000
        assert ms.denominator == 1 and ms > 0
        self.ms += int(ms)

    def listing(self):
        if self.ms >= self.gecko_cool:
            for name in ("new_pools", "trending_pools"):
                if self.window.discover(name):
                    self.pages.append((self.ms, name))
                    return name
        return None

    def tape(self):
        coro = self.window.trade(lambda: self.ms < self.gecko_cool)
        try:
            coro.send(None)
        except StopIteration as answer:
            if not answer.value:
                self.pages.append((self.ms, "tape"))
            return answer.value
        finally:
            coro.close()
        raise AssertionError("real wait")

    def jupiter(self, kind):
        assert self.ms >= max(self.jump_cool, self.jump_due)
        self.jup.append((self.ms, kind))
        self.jump_due = self.ms + GAP


def cycle(p, index, config, *, individual=False, hard30=False):
    t = config
    assert 1 <= t.n <= 3 and 0 < t.leg < 4500
    assert 0 < min(t.marks,t.safety,t.migration,t.macro,t.tape,t.discovery,t.listing,t.dex)
    assert max(t.discovery,t.listing,t.dex,t.safety,t.macro) < 5000
    assert t.marks < 4500 and t.migration < 6000 and t.tape < 6000
    start = p.ms
    handoff = min(start + STEP, TOTAL)
    overall = handoff if hard30 else TOTAL
    listing = p.listing()
    p.ms += max(t.discovery, t.listing if listing else 0)
    dex = p.ms
    p.ms += t.dex
    audit = p.ms
    p.ms += t.safety
    out = dict(index=index, method=METHODS[index-1], start=start, listing=listing,
               price=None, pages=[], phase=None, raw=0, timely=0, fresh=0, rows=[])
    def held(reason):
        out.update(hold=reason, finished=p.ms)
        return out
    p.ms = max(p.ms, p.jump_due)
    if p.ms < p.jump_cool:
        return held("price cooldown")
    if p.ms >= handoff:
        p.ms = handoff
        return held("pre-handoff late")
    price = out["price"] = p.ms
    p.jupiter("shared price")
    p.ms += t.marks
    expiry = dict(mint=price+30000-t.mint_age, price=price+60000-t.price_age,
                  dex=dex+90000, migration=dex+90000, audit=audit+600000)
    if p.ms > min(expiry.values()):
        return held("marks expired")
    p.ms += t.migration
    if p.ms > min(expiry.values()):
        return held("safety expired")
    expiry["macro"] = p.ms + 600000
    # Each row in this conditional model has independently passed its original checks.
    p.ms += 2*t.macro
    pages = out["pages"]
    for i in range(t.n):
        if p.ms >= handoff:
            break
        called = p.ms
        status = p.tape()
        if status:
            out["tape_hold"] = status
            break
        sent = p.ms
        p.ms += t.tape
        if index == t.tape_429 and i == 0:
            p.gecko_cool = p.ms + 60000
            p.window.throttled()
            out["tape_hold"] = "429"
            break
        if p.ms >= called + 6000:
            out["tape_hold"] = "timeout"
            break
        pages.append(sent)
    if p.ms >= handoff:
        p.ms = handoff
        return held("handoff timeout")
    if not pages:
        return held("no tape")
    phase = out["phase"] = p.ms
    lock_deadline = min(overall, phase+CAP)
    stop = None
    for seat, tape in enumerate(pages,1):
        until = {**expiry, "flow":tape+120000, "sale":tape+120000-t.sale_age}
        tight = min(until, key=until.get)
        end = min(overall, p.ms+CAP) if individual else lock_deadline
        row = dict(seat=seat, starts=[], status="complete", tight=tight, until=until[tight])
        out["rows"].append(row)
        for side in ("entry","reverse"):
            if stop or p.ms > row["until"]:
                row["status"] = stop or f"{tight} expired"
                break
            p.ms = min(end, max(p.ms, p.jump_due))
            if p.ms >= end:
                row["status"] = "timeout"
                break
            if p.ms > row["until"]:
                row["status"] = f"{tight} expired"
                break
            row["starts"].append(p.ms)
            p.jupiter(side)
            p.ms = min(p.ms+t.leg,end)
            if p.ms >= end:
                row["status"] = "timeout"
                break
            if index == t.leg_429 and seat == 1 and side == "entry":
                row["status"] = "429"
                p.jump_cool = p.ms + 60000
                stop = "cooldown"
                break
            if p.ms > row["until"]:
                row["status"] = f"{tight} expired"
                break
            assert p.ms-row["starts"][0] <= 12000
        row["finished"] = p.ms
        formed = row["status"] == "complete"
        out["raw"] += formed
        row["timely"] = formed and p.ms < lock_deadline
        out["timely"] += row["timely"]
    p.ms += t.review
    for row in out["rows"]:
        row["fresh"] = (row["timely"] and p.ms <= row["until"]
                        and p.ms-row["starts"][0] <= 60000 and p.ms < overall)
        out["fresh"] += row["fresh"]
    out["finished"] = p.ms
    return out

def calendar(t, *, individual=False, hard30=False):
    p = Pace()
    history = []
    for i in range(1, 13):
        if history:
            p.ms = max(p.ms, history[-1]["start"]+STEP)
        assert p.ms < TOTAL
        row = cycle(p, i, t, individual=individual, hard30=hard30)
        history.append(row)
    assert p.ms <= TOTAL
    assert all(y[0]-x[0] >= GAP for x,y in zip(p.jup,p.jup[1:]))
    assert all(y[0]-x[0] >= 350 for x,y in zip(p.pages,p.pages[1:]))
    assert all(y[0]-x[0] >= 60050 for x,y in zip(p.pages,p.pages[7:]))
    starts = Counter(label for _,label in p.jup)
    assert starts['shared price'] <= 12 and starts['entry']+starts['reverse'] <= 72
    summary = dict(listings=[d["index"] for d in history if d["listing"]],
                   completed=[sum(r[k] for r in history) for k in ("raw","timely","fresh")],
                   fresh_by_method={m:sum(r["fresh"] for r in history if r["method"]==m) for m in "AB"},
                   hold={r["index"]:r["hold"] for r in history if "hold" in r},
                   seats=[sum(row["fresh"] for r in history for row in r["rows"]
                              if row["seat"]==j) for j in (1,2,3)],
                   starts=dict(starts), total_ms=p.ms)
    return summary, history


CASES = dict(fast=Trace(), one=Trace(n=1), two=Trace(n=2), slow=Trace(leg=3500),
             old_mint=Trace(mint_age=14000, macro=2000, safety=3500),
             old_price=Trace(price_age=49000), old_sale=Trace(sale_age=111000),
             review_delay=Trace(review=60001),
             cooldown1=Trace(leg_429=1), cooldown4=Trace(leg_429=4),
             gecko=Trace(tape_429=1),
             backlog=Trace(discovery=2500,dex=2500,safety=4000,marks=1000,
                           migration=2500,macro=3000,tape=1000,leg=2500))

