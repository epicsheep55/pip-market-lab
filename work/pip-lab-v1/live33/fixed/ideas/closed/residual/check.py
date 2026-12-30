"""Read the sealed anonymous study only. No project imports or market calls."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[2] / "operator/study"
SEALS = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
RELEASE = "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"


def unique(items):
    data = {}
    for key, value in items:
        if key in data:
            raise ValueError("Duplicate record key")
        data[key] = value
    return data


def check():
    if not __debug__:
        raise RuntimeError("Use Python without optimization")

    def pinned(path, digest):
        raw = (STUDY / path).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Seal mismatch " + path)
        return json.loads(raw, object_pairs_hook=unique) if path.endswith(".json") else raw.decode()

    seals = pinned("Seals.json", SEALS)
    src = pinned("release.py", RELEASE).splitlines()
    names = ["Research", "Round1", "Round2", "Round3", "Observations", "Detail"]
    assert set(seals) == {n + ".json" for n in names}
    reg, r1, r2, r3, obs, detail = [pinned("one/" + n + ".json", seals[n + ".json"]) for n in names]
    assert reg["code"] == RELEASE and reg["first"] == 1 and reg["network_retries"] == 0
    assert detail["authorization"] is False and detail["halt"] is None
    assert "METHODS='ABBA'+'BAAB'+'ABBA'" in src[112]
    assert "self.method='Order' if METHODS[self.position-1]=='A' else 'Build'" in src[474]
    assert "self.bps=74 if self.method=='Order' else 75" in src[475]
    assert "new=c.mint not in self.coins" in src[711] and "if new and not held:first.append(slot)" in src[714]
    assert "selected=True,started=False" in src[716]
    assert reg["scheduled"] == list("ABBABAABABBA")
    protocol = {"A": ("order", 74), "B": ("build", 75)}
    methods = [protocol[letter] for letter in reg["scheduled"]]
    assert obs["start_us"] == reg["start_us"] == reg["sealed_us"] + 5_000_000
    assert obs["until_us"] == reg["until_us"] == reg["start_us"] + 1_800_000_000
    cycles, requests = [], []
    previous = seals["Research.json"]
    for i, group in enumerate((r1, r2, r3), 1):
        assert group["previous"] == previous and group["halt"] is None
        assert [c["position"] for c in group["cycles"]] == list(range(4*i-3, 4*i+1))
        assert all(4*i-3 <= r["position"] <= 4*i for r in group["requests"])
        cycles.extend(group["cycles"])
        requests.extend(group["requests"])
        previous = seals[f"Round{i}.json"]
    assert previous == detail["terminal"] and cycles == obs["cycles"] and requests == detail["requests"]
    screens = unique((item["position"], item["health"]) for item in detail["screens"])
    assert set(screens) == set(range(1, 13))

    def by_slot(rows):
        return unique(((r["position"], r["slot"]), r) for r in rows)

    diagnostics, evidence = by_slot(detail["diagnostics"]), by_slot(detail["details"])
    all_keys = {(p, s) for p in range(1, 13) for s in (1, 2, 3)}
    assert set(diagnostics) == set(evidence) == all_keys
    price, entries = [], {}
    last_us = last_ns = 0
    for r in requests:
        p, s = r["position"], r["slot"]
        assert cycles[p-1]["screen_us"] <= r["us"] <= cycles[p-1]["review_us"]
        assert r["us"] >= last_us and r["ns"] >= last_ns
        last_us, last_ns = r["us"], r["ns"]
        if r["kind"] == "price":
            assert s == 0
            price.append(p)
        else:
            assert r["kind"] == "entry" and (p, s) in all_keys and (p, s) not in entries
            entries[p, s] = r
    assert len(price) == detail["counts"]["price"] and len(entries) == detail["counts"]["entry"]

    # Identify first selections globally before splitting the fixed chronology into subgroups.
    coins, pools = {}, {}
    appearances, rows, refusal = defaultdict(list), [], Counter()
    last_end = reg["start_us"]
    for cycle in cycles:
        p = cycle["position"]
        health = screens[p]
        assert last_end <= cycle["screen_us"] <= cycle["review_us"] < reg["until_us"]
        assert cycle["review_us"] - cycle["screen_us"] < 30_000_000
        last_end = cycle["review_us"]
        assert health["position"] == p and health["selected"] == health["ranked"] == 3
        assert health["slots"] == "1,2,3" and health["state"] == "partial"
        assert health["quote_1"] == health["quote_2"] == "partial" and health["invalid"] == 0
        assert [r["slot"] for r in cycle["rows"]] == [1, 2, 3]
        assert len({r["coin"] for r in cycle["rows"]}) == len({r["pool"] for r in cycle["rows"]}) == 3
        method, bps = methods[p-1]
        for row in cycle["rows"]:
            s, coin, pool = row["slot"], row["coin"], row["pool"]
            assert type(coin) is type(pool) is int and row["selected"] is True and row["started"] is False
            first = coin not in coins
            if first:
                assert coin == len(coins) + 1
            if pool not in pools:
                assert pool == len(pools) + 1
            assert coins.setdefault(coin, pool) == pool and pools.setdefault(pool, coin) == coin
            appearances[coin].append([p, s])
            diag, extra = diagnostics[p, s], evidence[p, s]
            reason, attempt = diag["reason"], row["attempt"]
            assert first == (reason != "repeat")
            assert reason in ("repeat", "safety_refused", "assigned")
            assert row["preflight"] is {"repeat": None, "safety_refused": False, "assigned": True}[reason]
            assigned = reason == "assigned"
            assert assigned == (attempt is not None) == ((p, s) in entries)
            assert extra["dispatches"] == int(assigned) and extra["measures"] is None
            if assigned:
                assert attempt["method"] == method and attempt["bps"] == bps
                assert attempt["amount"] == row["amount"] and attempt["event"] == "entry_refused"
                assert extra["begin_ns"] <= entries[p, s]["ns"] <= extra["finish_ns"] <= extra["review_ns"]
                refusal[attempt["reason"]] += 1
            rows.append((p, s, coin, method, first, assigned))
    assert set((r[0], r[1]) for r in rows) == all_keys
    assert price == sorted({p for p, _ in entries})
    assert len(coins) == len(pools) == detail["counts"]["rug"] == 8
    assert [r[2] for r in rows if r[1] == 1] == [1] * 12

    # Inspect the exceptional Build case directly from Round3, independently of the aggregate.
    tenth, = [c for c in r3["cycles"] if c["position"] == 10]
    spot, = [r for r in tenth["rows"] if r["slot"] == 3]
    req, = [r for r in r3["requests"] if (r["position"], r["slot"]) == (10, 3)]
    assert reg["scheduled"][9] == "B" and entries[10, 3] == req
    assert spot["coin"] == spot["pool"] == 7 and appearances[7][0] == [10, 3]
    assert spot["attempt"] == dict(method="build", bps=75, amount=500000,
                                   event="entry_refused", reason="entry_impact")

    def counts(group):
        first, assigned = sum(r[4] for r in group), sum(r[5] for r in group)
        return dict(selected=len(group), first=first, repeated=len(group)-first, safety_refused=first-assigned,
                    entry_requests=assigned, entry_refused=assigned, sale_requests=0)

    cuts = dict(total=counts(rows), rank_1=counts([r for r in rows if r[1] == 1]),
                ranks_2_3=counts([r for r in rows if r[1] > 1]))
    for rank in (2, 3):
        cuts[f"rank_{rank}"] = counts([r for r in rows if r[1] == rank])
    for method in ("order", "build"):
        cuts[method] = counts([r for r in rows if r[3] == method])
    initial = {r[2] for r in rows if r[0] == 1}
    cuts["initial_cohort"] = counts([r for r in rows if r[2] in initial])
    cuts["later_cohort"] = counts([r for r in rows if r[2] not in initial])
    for field, total in cuts["total"].items():
        assert total == cuts["rank_1"][field] + cuts["ranks_2_3"][field] == cuts["order"][field] + cuts["build"][field]
        assert cuts["ranks_2_3"][field] == cuts["rank_2"][field] + cuts["rank_3"][field]
        assert total == cuts["initial_cohort"][field] + cuts["later_cohort"][field]
    assert cuts["order"]["entry_requests"] == 4 and cuts["build"]["entry_requests"] == 1
    first_rows = [dict(coin=c, pool=coins[c], position=p, rank=s, method=m,
                       disposition=diagnostics[p,s]["reason"]) for p,s,c,m,new,_ in rows if new]
    assert len(first_rows) == len(coins) and len(appearances[1]) == 12
    return dict(seals_sha256=SEALS, release_sha256=RELEASE, chain_verified=True,
                screens=len(cycles), missing_positions=[], missing_slots=[], partial_discovery=len(screens),
                schedule="".join(reg["scheduled"]), counts=cuts, coins=len(coins), pools=len(pools),
                first_rows=first_rows,
                appearances_position_rank={str(c): v for c, v in appearances.items()},
                first_per_position=[sum(r[4] for r in rows if r[0] == p) for p in range(1, 13)],
                distinct_coin_rank=len({(r[2], r[1]) for r in rows}),
                distinct_coin_method=len({(r[2], r[3]) for r in rows}),
                refusal_reasons=dict(sorted(refusal.items())), position_10_rank_3=spot["attempt"])


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Selection.json").read_bytes()):
        raise SystemExit("Mismatch in anonymous selection summary")
    print("PASS", result["counts"])
