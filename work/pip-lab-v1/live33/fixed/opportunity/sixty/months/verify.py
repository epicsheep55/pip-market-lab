"""Prior closed discovery counters only. Never open a current observation or reader."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

OPERATOR = Path(__file__).resolve().parents[3] / "operator"
PLAN = "700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860"
DETAIL = "a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f"


def sealed(name, pin):
    data = (OPERATOR / name).read_bytes()
    assert sha256(data).hexdigest() == pin
    return data


def exposure(retained, absent, slots):
    """Witness each direct overlap count under unrestricted missing ranks.

    Ordinals indicate ranks within this example only. Restoring unobserved items
    before or after the visible list preserves the visible order in both cases.
    """
    assert 0 <= slots <= retained and absent >= 0
    visible = list(range(retained))
    unknown = list(range(retained, retained + absent))
    possible = []
    for n in range(min(slots, absent) + 1):
        full = unknown[:n] + visible + unknown[n:]
        assert [i for i in full if i < retained] == visible
        possible.append(len(set(visible[:slots]) - set(full[:slots])))
    assert possible == list(range(min(slots, absent) + 1))
    return possible[-1]


def verify():
    plan = sealed("sixty/Plan.md", PLAN).decode()
    assert all(s in plan for s in ("12 original positions", "up to three per screen",
                                    "600,000 micro-USDC", "Zero assignments yields no availability estimate"))
    data = json.loads(sealed("study/one/Detail.json", DETAIL))
    assert len(data["screens"]) == 12 and data["halt"] is None
    assert data["authorization"] is False and not data["guard"] and not data["problems"]
    assert data["statuses"]["dex_quotes_200"] == data["counts"]["dex_quotes"]
    slot_order = [(p, s) for p in range(1, 13) for s in range(1, 4)]
    assert [(d["position"], d["slot"]) for d in data["diagnostics"]] == slot_order
    total, groups = Counter(), []
    for p, page in enumerate(data["screens"], 1):
        h = page["health"]
        assert p == page["position"] == h["position"]
        assert h["state"] == "partial" and h["expired"] == h["invalid"] == 0
        assert h["quote_1"] == h["quote_2"] == "partial"
        assert h["slots"] == "1,2,3" and h["ranked"] == h["selected"] == 3
        assert all(type(h[k]) is int and h[k] >= 0 for k in ("leads","watch_ids","priced","selected"))
        # Ordinary and additional watch lookups are disjoint within each screen.
        requested = h["leads"] + h["watch_ids"]
        retained, selected = h["priced"], h["selected"]
        absent = requested - retained
        assert 0 <= selected <= retained <= requested
        diag = [d for d in data["diagnostics"] if d["position"] == p]
        labels = Counter(d["reason"] for d in diag)
        assert labels.keys() <= {"repeat", "safety_refused", "assigned"}
        assert all((d["reason"] == "repeat") == (d["flags"] == {}) for d in diag)
        originals = selected - labels["repeat"]
        assert originals == labels["safety_refused"] + labels["assigned"]
        counts = dict(requested=requested, retained=retained, absent=absent, selected=selected,
                      retained_outside_slots=retained-selected, repeats=labels["repeat"],
                      first_reviews=originals, safety_holds=labels["safety_refused"],
                      max_direct_displacements=exposure(retained, absent, selected))
        groups.append(dict(position=p, **counts))
        total.update(counts)
    assert total["requested"] == total["retained"] + total["absent"] == 709
    assert total["retained"] == total["retained_outside_slots"] + total["selected"] == 673
    assert total["selected"] == total["repeats"] + total["first_reviews"] == 36
    assert (total["repeats"], total["first_reviews"], total["safety_holds"]) == (28, 8, 3)
    assert all(s["max_direct_displacements"] == s["absent"] == 3 for s in groups)
    assert exposure(60, 0, 3) == 0 and exposure(60, 1, 3) == 1 and exposure(60, 9, 3) == 3
    return dict(prior_counts=dict(total), prior_positions=groups, partial_positions=len(groups),
                prior_screens_with_first_review=sum(bool(s["first_reviews"]) for s in groups),
                prior_direct_displacement_bounds=[0,total["max_direct_displacements"]],
                prior_backfills_allowed=0, plan_assignment_capacity=[0,12*3], plan_availability=None)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
