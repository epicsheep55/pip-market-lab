"""Offline independent same-screen overlap certificate for the sealed discovery sample."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "operator/coverage"


def pinned(name, digest):
    raw = (ROOT / name).read_bytes()
    assert sha256(raw).hexdigest() == digest
    return raw


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    # Source text only. Neither collector nor chooser is imported.
    source = pinned("measure.py","b3d88699a11332a717ecf1daac963f1d25af6b5d71a1fc8dd27950543af80181")
    rule = pinned("allocation.py","d2d62f33e7cf57c0fefaa1fa86dff97ac573dc01d9067a7668674f7bc80562d3")
    loader = pinned("../study/release.py","4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897")
    finder = pinned("../../opportunity/discovery/discover.py",
                    "97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c")
    setup = pinned("../trial02/agents/market.py",
                   "96f07dc35d0ac97749c7a732a4010063c40a6f955b38be7c7cbc7ff9d33c87a3")
    assert b"'trial02'" in loader and b"self.history = {}, {}, {}" in finder
    assert b"series.append((c.observed_at, c.price))" in finder and b"if len(bars) < 3:" in setup
    assert b"self.protected.update" in source and b"self.research.update(chosen)" in source
    assert b"if not i or" in rule and b"x['tier']>=max(1,c['tier'])" in rule
    archive = json.loads(pinned("first/Discovery.json",
        "2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5"))
    assert archive["halt"] is None and not archive["issues"] and not archive["rejections"]
    assert len(archive["events"]) == 12
    seen, prior, exposed = set(), set(), set()
    blocked, movable, overlap, options = Counter(), [], [], []
    first, repeats, nonleader, spare, ready_spare, actual = [], [], [], [], [], []
    for p,e in enumerate(archive["events"],1):
        assert e["position"] == p and e["state"] == "partial"
        rows, chosen = e["rows"], e["baseline"]
        tokens = {x["coin"]:x for x in rows}
        pools = Counter(x["pool"] for x in rows)
        assert len(tokens) == len(rows) and len(set(chosen)) == len(chosen) == 3
        assert all(tokens[k]["valid"] for k in chosen)
        if p <= 2:
            assert not any(x["ready"] for x in rows)
        # Recompute eligibility at entry to each position. No future protection or identity.
        outside = [x for x in rows if x["coin"] not in chosen]
        unseen = [x for x in outside if x["coin"] not in exposed]
        available = [x for x in unseen if x["valid"] and pools[x["pool"]]==1
                     and x["canonical"] and x["tier"]>0]
        spare.append(len(available))
        ready_spare.append(sum(x["ready"] for x in available))
        first.append(len(set(chosen)-seen))
        repeats.append(3-first[-1])
        nonleader.append(len(set(chosen[1:]) & seen))
        compatible = 0
        for slot,k in enumerate(chosen,1):
            if k not in seen:
                continue
            c = tokens[k]
            assert not c["surge"] and c["tier"] != 3
            reason = ("leader" if slot==1 else "both" if k in prior and c["ready"]
                      else "prior_only" if k in prior else "current_only" if c["ready"] else "free")
            blocked[reason] += 1
            peers = [r for r in available if r["tier"]>=c["tier"] and (r["direct"] or not c["direct"])]
            if peers:
                overlap.append([p,slot,len(peers)])
            if reason == "free":
                movable.append([p,slot])
                compatible += len(peers)
                others = [r for r in outside if r["tier"]>0]
                assert c["tier"] == 2 and len(unseen) == 34 and all(r["tier"]==0 for r in unseen)
                assert len(others) == 2 and all(r["tier"]==1 and r["coin"] in exposed for r in others)
        # A necessary condition even without every nonleader protection or tier match.
        options.append(nonleader[-1]*len(available))
        actual.append(compatible)
        assert e["edges"] == compatible == 0 and e["chosen"] == chosen
        seen.update(chosen)
        exposed.update(e["chosen"])
        prior.update(k for k in chosen if tokens[k]["ready"] or tokens[k]["surge"]
                     or tokens[k]["tier"]==3)
    assert blocked == dict(leader=11,both=5,prior_only=4,current_only=3,free=1)
    assert sum(first) == 12 and sum(repeats) == 24 and sum(nonleader) == 13
    assert movable == [[7,2]] and overlap == [[2,1,2],[3,1,1]]
    assert spare == [3,2,2,1]+[0]*8 and not any(ready_spare)
    assert not any(nonleader[:4]) and not any(options) and not any(actual)
    return dict(repeats=sum(repeats), exclusions=dict(blocked), protected=sum(repeats)-len(movable),
                movable=movable, nonleader_by_screen=nonleader, unseen_active_by_screen=spare,
                ready_outside=sum(ready_spare), cold_start_minimum=sum(spare[:2]),
                compatible_ignoring_protections=overlap,
                leader_preserved_upper=sum(options), admissible_pairs=sum(actual))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
