"""Information loss at the monitor boundary, using only labeled fictional witnesses."""
from hashlib import sha256
from pathlib import Path


LAB = Path(__file__).resolve().parents[3]
SOURCES = {"live33/validation/Contract.md":
           "7e132a8b6d6c90227207db0514d11bd1c0a30f08ebfe696b5082a01d665976f9"}
TARGET = ("mint-A", "pool-A", 500000)
OTHER = ("mint-B", "pool-B", 500000)
LARGER = ("mint-A", "pool-A", 750000)
# All completed pairs were locally valid at their respective reviews.
# Seconds here are invented offsets. Publication is at 161 in cycle 7.
RECENT = (101, 102)
OLDER = (100, 101)


def witness(rows):
    # Use only these fixed examples, with either two completed leg times or a
    # failed request. This projection is not a monitor or a receipt validator.
    expiries = {key: min(legs)+60 for key, legs in rows if legs is not None}
    visible = dict(cycle=7, published_at=161, requested=len(rows), skipped=0,
                   failed=len(rows)-len(expiries), completed=len(expiries),
                   fresh_until=max(expiries.values()))
    return dict(aggregate=visible, target_expiry=expiries.get(TARGET),
                target_fresh=TARGET in expiries and expiries[TARGET] >= 161)


def contrast(left, right):
    a, b = witness(left), witness(right)
    if (a["aggregate"] != b["aggregate"] or a["aggregate"]["fresh_until"] != 161
            or a["target_fresh"] is not True or b["target_fresh"] is not False):
        raise AssertionError("Lost the indistinguishable aggregate counterexample")
    return dict(aggregate=a["aggregate"], left=left, right=right,
                target_fresh=[a["target_fresh"], b["target_fresh"]],
                target_expiries=[a["target_expiry"], b["target_expiry"]])


def proof():
    name, expected = next(iter(SOURCES.items()))
    if sha256((LAB / name).read_bytes()).hexdigest() != expected:
        raise ValueError("The announced aggregation specification changed")
    # One completion per history is minimal. With no completion neither could
    # witness a fresh target. Then keep both market identities fixed as well.
    examples = {
        "same_size_other_market": contrast([(TARGET, RECENT)], [(OTHER, RECENT)]),
        "same_market_other_size": contrast([(TARGET, RECENT)], [(LARGER, RECENT)]),
        "same_candidates": contrast([(TARGET, RECENT), (OTHER, OLDER)],
                                    [(TARGET, OLDER), (OTHER, RECENT)]),
        "missing_target": contrast([(TARGET, RECENT), (OTHER, None)],
                                   [(TARGET, None), (OTHER, RECENT)]),
    }
    # Both worlds can also share every non-candidate fact below. A newer
    # reference and vote add no identifying information to identical reports.
    context = dict(reference_at=159, vote_at=160, reserved_cycle=8)
    for pair in examples.values():
        a, b = witness(pair["left"]), witness(pair["right"])
        if (a["aggregate"] | context) != (b["aggregate"] | context):
            raise AssertionError("Auxiliary observations distinguish the worlds")
    return dict(checks=2*len(examples), target=TARGET, examples=examples,
                same_auxiliary_context=context, synthetic=True,
                decision="An expiry for any pair cannot identify the requested 50-cent pair.",
                disproof="With the same two markets, both pairs completed. Swapping their timestamps preserves the aggregate expiry of 161 but moves the target expiry from 161 to 160. Identical newer votes and references cannot resolve this.",
                next_test="Bind both timestamps to the selected scan, market, pool and amount in the published cycle. A missing target remains unproved.",
                verified_trades=0, official_credit=0, live_authority=False)
