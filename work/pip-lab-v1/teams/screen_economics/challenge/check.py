"""Synthetic selection and quantity examples only. No file, service or voting inputs."""
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
from math import floor
import json

START = int(datetime(2026,12,28,2,tzinfo=timezone.utc).timestamp())
WIDTH = 7200
COUNT = 10
HURDLE = 620_000 + 2 * 3000
LOW, HIGH = 610_000, 631_000
GROUPS = ("all", "strong", "approved", "priced")
# Offset in seconds, anonymous pool number, pre-existing label, evidence amount.
# Strong and approved memberships overlap by construction. No ballot is computed.
HISTORIES = (
    (0,   1, "both", None), (600, 1, "both", HIGH),
    (60,  2, "strong", None), (660, 2, "other", LOW),
    (120, 3, "other", HIGH), (720, 3, "strong", LOW), (1320, 3, "both", HIGH),
    (180, 4, "other", LOW), (780, 4, "both", HIGH),
    (240, 5, "strong", LOW), (840, 5, "other", HIGH),
    (300, 6, "other", None), (360, 7, "both", HIGH), (420, 8, "strong", None),
)


def require(value):
    if not value:
        raise ValueError("synthetic check failed")


def window(stamp):
    i = (stamp-START)//WIDTH
    return i if 0 <= i < COUNT else None


def choose(records):
    cohorts = {label:{} for label in GROUPS}
    for event in sorted(records):
        offset, pool, label, amount = event
        block = window(START + offset)
        if block is None:
            continue
        memberships = (True, label in ("strong","both"), label=="both", amount is not None)
        for enabled, name in zip(memberships, GROUPS, strict=True):
            if enabled:
                cohorts[name].setdefault((block,pool),event)
    return cohorts


def profile(items):
    amount = [e[-1] for e in items.values()]
    below = sum(x is not None and x < HURDLE for x in amount)
    missing = amount.count(None)
    return dict(starts=len(amount), missing=missing, below=below,
                sufficient_minimum=len(amount)-missing-below)


def sampling():
    cohorts = choose(HISTORIES)
    require(cohorts == choose(reversed(HISTORIES)))
    require(all(r[-1] is None or r[-1] >= 595000 for r in HISTORIES))
    counts = {label:profile(items) for label,items in cohorts.items()}
    expected = {"all":(8,4,2,2), "strong":(7,3,2,2), "approved":(4,1,0,3), "priced":(6,0,3,3)}
    require({k:tuple(v.values()) for k,v in counts.items()} == expected)
    hits = Counter(row for group in cohorts.values() for row in group.values())
    pool_periods = set().union(*cohorts.values())
    require((sum(hits.values()),len(hits),len(pool_periods)) == (25,13,8))
    require(set(b for b,_ in pool_periods)=={0})
    # Broken procedure. Require a price before choosing the first approved record.
    replaced = choose(r for r in HISTORIES if r[-1] is not None)["approved"]
    shifted = sum(cohorts["approved"][k] != v for k,v in replaced.items())
    require(shifted==1 and profile(replaced)==dict(starts=4,missing=0,below=0,sufficient_minimum=4))
    return dict(first=counts, memberships=sum(hits.values()), distinct_rows=len(hits),
                pool_windows=len(pool_periods), windows_without_observations=COUNT-1,
                priced_rows_replacing_first_review=sum(v!=cohorts["all"][k] for k,v in cohorts["priced"].items()),
                missing_approved_hidden_by_replacement=shifted)


def quantities():
    q0=100
    # One independently specified exact-lot observation and two incompatible quantities.
    quotes = ((90,567000),(100,625999),(110,693000),(None,None))
    counts=Counter()
    scaled_errors=0
    for quantity,proceeds in quotes:
        if quantity is None:
            counts["missing"]+=1
            continue
        if quantity==q0:
            require(proceeds == HURDLE-1)
            counts["exact_below"]+=1
            continue
        if quantity<q0:
            counts["partial_unpriced_residual"]+=1
            require(q0-quantity==10 and proceeds<HURDLE)
        else:
            counts["insufficient_inventory"]+=1
            require(quantity-q0==10)
        # Negative control only. This number never contributes to the valid comparison.
        scaled = Fraction(proceeds*q0,quantity)
        require(scaled==630000)
        scaled_errors+=int(scaled>=HURDLE)
    require(scaled_errors==2 and len(counts)==4)
    # Published two-account sensitivity at $60 per native unit and USDC parity.
    initial=820000
    reserved = Fraction((767350+754475+50000)*60,1000)
    resized = floor(initial-reserved)
    require(resized==725690 and initial!=resized)
    return dict(comparisons=dict(counts),false_coverage_if_scaled=scaled_errors,
                original_input_micro=initial,resized_input_micro=resized,needs_new_quote=True)


def boundaries():
    require(window(START-1) is None and window(START+WIDTH*COUNT) is None)
    for i in range(COUNT):
        require(window(START+i*WIDTH)==i and window(START+(i+1)*WIDTH-1)==i)
    shifted=choose(((WIDTH-1,1,"both",LOW),(WIDTH,1,"both",HIGH)))
    require(all(len(group)==2 for group in shifted.values()))
    return {"intervals":COUNT,"edge_probes":2*COUNT+2,"one_pool_across_boundary":2}


if __name__=="__main__":
    print(json.dumps(dict(synthetic_only=True, scope="No observations or votes.",
                          boundaries=boundaries(),sampling=sampling(),quantities=quantities()),indent=2))
