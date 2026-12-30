"""PIP-470. Integrated decision-prefix check through the first opening only."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import runpy

HOME = Path(__file__).resolve().parent.parent
DRIVER = HOME.parents[1] / "ideas" / "next" / "challenger.py"
PIN = "8f2af3cef0b4aef074e088558e8fd303e9605d9b52db0074e14d875420d9ff6f"
FEEDS = ("kucoin", "binance")
ARMS = {(f, m) for f in FEEDS for m in (0, 200)}


def verify():
    assert sha256(DRIVER.read_bytes()).hexdigest() == PIN
    challenge = runpy.run_path(str(DRIVER))["challenge"]
    fixture = runpy.run_path(str(HOME / "synthetic.py"))["frames"]
    frames = tuple(islice(fixture(), 170))
    assert len(frames) == 170 and [x[0]["hour"] for x in frames] == list(range(-168, 2))
    trials = Counter()

    def run(label, through, feed=None, mutate_at=None, **patch):
        prefix = frames[:169 + through]
        if feed:
            assert mutate_at == through and len(prefix) == 169 + through
            prefix = prefix[:-1] + (tuple(
                dict(r, **patch) if r["feed"] == feed and r["symbol"] == "BNB" else r
                for r in prefix[-1]),)
        data = challenge(iter(prefix), synthetic=True)
        assert data["withheld"] and data["result"] is None and data["fresh_sales"] == 0
        assert data["synthetic"] and not data["real_authority"]
        records = {(r["feed"], r["micro"]): r for r in data["records"]}
        assert len(records) == len(data["records"])
        assert set(data["retained_cash"]) == ARMS
        assert set(data["unresolved"]) == {
            arm for arm, leg in records.items() if leg["status"] in {"pending", "held"}}
        assert data["outstanding"] == sum((r["debit"] for r in records.values()), D(0))
        for arm, balance in data["retained_cash"].items():
            assert balance == 8 - (records[arm]["debit"] if arm in records else D(0))
        trials[label] += 1
        return data, records

    prior, pending = run("prior", -1)
    at_d, at_d_legs = run("decision_hour", 0)
    opened, held = run("opening", 1)
    assert [x["at_hour"] for x in (prior, at_d, opened)] == [0, 1, 2]
    assert all(x["causes"] == ("missing frame",) for x in (prior, at_d, opened))
    intent = prior["reviews"]
    assert intent == at_d["reviews"] == opened["reviews"]
    assert intent == [dict(d=0, known_by=1800, kucoin=("BNB", 24), binance=("BNB", 24),
                           prior_ok=(True,) * 4, status="admitted")]
    assert set(pending) == set(held) == ARMS and pending == at_d_legs
    assert prior["outstanding"] == at_d["outstanding"] == 0
    assert all(r["status"] == "pending" and r["debit"] == 0 and r["net"] is None
               for r in pending.values())
    assert all(r["status"] == "held" and r["debit"] > 0 and r["net"] is None
               for r in held.values())
    fixed = ("d", "symbol", "hours", "entry", "feed", "micro", "cap")
    for feed in FEEDS:
        exact, same = run("prior_at_cutoff", -1, feed, -1, receipt=1800)
        assert exact["reviews"] == intent and same == pending
        late, empty = run("prior_too_late", -1, feed, -1, receipt=1801)
        assert late["at_hour"] == -1 and late["causes"] == (f"{feed}/BNB-timing",)
        assert not late["reviews"] and not empty and late["outstanding"] == 0
        changed, same = run("unused_decision_bar", 0, feed, 0, close=D(2500))
        assert changed["reviews"] == intent and same == pending
        # Change only that venue's opening bar or receipt. At 618.65 the
        # minimum lot fits 62 cents before the extra fee but not after it.
        for label, patch, statuses in (
            ("both_refuse", {"open": D(1000)}, ("open_refusal", "open_refusal")),
            ("extra_refuses", dict.fromkeys(("open", "low", "close"), D("618.65")),
             ("held", "open_refusal")),
            ("opening_deadline", {"receipt": 9000}, ("held", "held")),
            ("opening_too_late", {"receipt": 9001}, ("pending", "pending")),
        ):
            out, legs = run(label, 1, feed, 1, **patch)
            assert out["reviews"] == intent and set(legs) == ARMS
            if label == "opening_too_late":
                assert out["at_hour"] == 1 and out["causes"] == (f"{feed}/BNB-timing",)
            else:
                assert out["at_hour"] == 2 and out["causes"] == ("missing frame",)
            for arm, leg in legs.items():
                assert all(leg[k] == pending[arm][k] for k in fixed)
                if arm[0] != feed:
                    assert leg == held[arm]
                    assert out["retained_cash"][arm] == opened["retained_cash"][arm]
                    continue
                expected = statuses[arm[1] // 200]
                assert leg["status"] == expected
                if expected == "pending":
                    assert leg == pending[arm]
                elif expected == "open_refusal":
                    assert leg["net"] == leg["units"] == leg["debit"] == 0
                    assert leg["reason"] == "open" and leg["exit"] is None
                else:
                    assert leg["debit"] > 0 and leg["net"] is None
                    if label == "opening_deadline":
                        assert leg == held[arm]
    return dict(driver=PIN, synthetic_prefixes=sum(trials.values()), tests=dict(trials),
                longest_prefix_hours=len(frames), prior_commitment_unchanged=True,
                peer_legs_preserved=16, late_openings_pending=4,
                all_incomplete_withheld=True, completed_trials=0, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
