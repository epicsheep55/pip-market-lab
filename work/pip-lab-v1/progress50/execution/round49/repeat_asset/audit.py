"""Cross-candidate isolation probes for completed synthetic traces only."""
from copy import deepcopy
from itertools import combinations
import json


def _rename(t, i, mapping):
    """Change one invented identity consistently in its manifest and both events."""
    candidate = t["candidates"][i]
    for k in ("id", "mint", "pool"):
        candidate[k] = mapping.get(candidate[k], candidate[k])

    def replace(x):
        if type(x) is str:
            return mapping.get(x, x)
        if type(x) is dict:
            return {k: replace(v) for k, v in x.items()}
        if type(x) is list:
            return [replace(v) for v in x]
        return x

    for side in ("buy", "sale"):
        ev = t["events"][candidate[side]]
        for k in ("candidate", "src", "dst"):
            ev[k] = replace(ev[k])
        ev["body"] = json.dumps(replace(json.loads(ev["body"]))).encode()


def check(fixture, seal, review):
    counts = dict(clean=0, ambiguous=0, mismatched=0, cross_batch=0, spliced=0)
    base = fixture()
    ids = [c["id"] for c in base["candidates"]]
    assert ids == ["A", "B", "C"]
    assert len({(c["principal"], c["tokens"], c["back"]) for c in base["candidates"]}) == 1

    def probe(group, t, kept, *, pins=None, minimum_hold=()):
        saved = deepcopy(t)
        result = review(t, seal(t) if pins is None else pins)
        assert saved == t and result["calls"] == result["delay_ms"] == 0
        assert not set(result["kept"]).intersection(result["held"])
        if kept is not None:
            assert result["kept"] == kept, (group, kept, result["kept"])
        assert not set(minimum_hold).intersection(result["kept"])
        counts[group] += 1

    probe("clean", base, ids)
    for i, j in combinations(range(3), 2):
        # A collision must exclude both claimants, regardless of which appeared first.
        for old, new in (("id", "id"), ("mint", "mint"), ("pool", "pool"),
                         ("mint", "pool"), ("pool", "mint"), ("pair", "pair")):
            t = fixture()
            source, dest = t["candidates"][i], t["candidates"][j]
            mapping = ({dest[k]: source[k] for k in ("mint", "pool")} if old == "pair"
                       else {dest[old]: source[new]})
            _rename(t, j, mapping)
            probe("ambiguous", t, [ids[3-i-j]], minimum_hold=(ids[i], ids[j]))

        # Keep numbers and displayed candidate names the same. Replace only one
        # payload. Neither matching amounts nor a correct sibling can repair it.
        for left, right in ((i, j), (j, i)):
            for side in ("buy", "sale"):
                t = fixture()
                a, b = t["candidates"][left], t["candidates"][right]
                ta, tb = t["events"][a[side]], t["events"][b[side]]
                assert ta["raw"] == tb["raw"] and ta["body"] != tb["body"]
                ta["body"] = tb["body"]
                probe("mismatched", t, [name for name in ids if name != a["id"]])
                t = fixture()
                a = t["candidates"][left]
                ev = t["events"][a[side]]
                payload = json.loads(ev["body"])
                target, = [step["swapInfo"] for step in payload["routePlan"]
                           if step["swapInfo"]["ammKey"] == a["pool"]]
                target["ammKey"] = t["candidates"][right]["pool"]
                ev["body"] = json.dumps(payload).encode()
                probe("mismatched", t, [name for name in ids if name != a["id"]])

    for i in range(3):
        t = fixture()
        subject = t["candidates"][i]
        _rename(t, i, {subject["pool"]: subject["mint"]})
        probe("ambiguous", t, [name for name in ids if name != ids[i]])
        t = fixture()
        t["batch"] = "batch-2"
        # Same ids, markets, exact lots and event offsets, distinct batch.
        probe("cross_batch", t, ids)
        old = seal(t)
        ev = t["events"][t["candidates"][i]["sale"]]
        payload = json.loads(ev["body"])
        payload["priceImpact"] = 0.375  # still admissible if originally captured
        ev["body"] = json.dumps(payload).encode()
        probe("spliced", t, None, pins=old, minimum_hold=[ids[i]])
        probe("cross_batch", t, ids)
        probe("cross_batch", base, ids)
        old = seal(t)
        t["batch"] = "batch-3"
        probe("spliced", t, None, pins=old, minimum_hold=ids)

    # Three overlapping claims form a chain. No first-wins or last-wins rule.
    t = fixture()
    a, b, c = t["candidates"]
    _rename(t, 1, {b["mint"]: a["mint"]})
    _rename(t, 2, {c["pool"]: b["pool"]})
    probe("ambiguous", t, [])
    probe("clean", fixture(), ids)
    assert counts == dict(clean=2, ambiguous=22, mismatched=24, cross_batch=9, spliced=6)
    return dict(**counts, total=sum(counts.values()), unique_markets=3, synthetic=True)
