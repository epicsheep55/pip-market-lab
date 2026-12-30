"""Reconcile the sealed comparison without executing its readers or contacting providers."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

FIXED = Path(__file__).resolve().parents[3]
STUDY = FIXED / "operator/study"
SEAL = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"


def checked(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest, path.name
    return data


def load():
    files = json.loads(checked(STUDY / "Seals.json", SEAL))
    rounds = [f"Round{i}.json" for i in range(1, 4)]
    assert set(files) == {"Research.json", "Detail.json", "Observations.json", *rounds}
    sealed = {n: json.loads(checked(STUDY / "one" / n, digest)) for n, digest in files.items()}
    reg, obs, detail = (sealed[n + ".json"] for n in ("Research", "Observations", "Detail"))
    checked(STUDY / "Registered.md", reg["plan"])
    checked(STUDY / "release.py", reg["code"])
    checked(FIXED / "opportunity/discovery/discover.py", reg["pins"]["discover"])
    checked(FIXED / "execution/screen/public_safety.py", reg["pins"]["safety"])
    manifest = json.loads(checked(FIXED / "operator/trial02.json", reg["trial"]))
    checked(FIXED / "operator/trial02/data/feeds.py", manifest["data/feeds.py"])
    assert not reg["network_retries"] and "".join(reg["scheduled"]) == "ABBABAABABBA"
    assert reg["start_us"] == obs["start_us"] and reg["until_us"] == obs["until_us"]
    previous = files["Research.json"]
    for i, n in enumerate(rounds):
        r = sealed[n]
        assert r["previous"] == previous and r["halt"] is None
        assert r["cycles"] == obs["cycles"][i*4:i*4+4]
        assert r["requests"] == [q for q in detail["requests"] if i*4 < q["position"] <= i*4+4]
        previous = files[n]
    assert previous == detail["terminal"] and not detail["authorization"]
    assert detail["halt"] is None and not detail["guard"] and not detail["problems"]
    assert detail["statuses"] == {k+"_200": v for k, v in detail["counts"].items()}
    return reg["scheduled"], obs, detail


def verify():
    arms, obs, detail = load()
    seen, pairs = set(), set()
    discovery, outcomes, chart, refusals = Counter(), Counter(), Counter(), Counter()
    by_arm = {arm: Counter() for arm in set(arms)}
    order = [(p, s) for p in range(1, 13) for s in range(1, 4)]
    for field in ("diagnostics", "details"):
        assert [(x["position"], x["slot"]) for x in detail[field]] == order
    prev = obs["start_us"]
    expected_requests, events = [], []
    for p, (arm, cycle, screen) in enumerate(zip(arms, obs["cycles"], detail["screens"], strict=True), 1):
        h = screen["health"]
        assert cycle["position"] == screen["position"] == h["position"] == p
        assert prev <= cycle["screen_us"] <= cycle["review_us"] < obs["until_us"]
        prev = cycle["review_us"]
        assert h["state"] == "partial" and h["invalid"] == h["expired"] == 0
        assert h["selected"] == h["ranked"] == len(cycle["rows"]) == 3 and h["slots"] == "1,2,3"
        assert h["profiles"] == h["boosts"] == "ok"
        assert h["new_pools"] == ("ok" if p in (4, 7, 10) else "deferred")
        assert h["trending_pools"] == ("ok" if p == 1 else "cached" if p <= 9 else "deferred")
        w = int(p in (10, 12))
        assert h["watch_ids"] == w and h["watch"] == ("ok" if w else "idle")
        n = (h["leads"]+29)//30
        groups = [h[f"quote_{i}"] for i in range(1, n+1)]
        assert groups == ["partial", "partial"] + ["ok"] * (n-2)
        pages = int(h["new_pools"] == "ok") + int(h["trending_pools"] == "ok")
        assert h["quotes"] == n+w and h["reads"] == 2 + pages + n + w
        # Distinct within each screen only. priced is after _watch_quotes.
        total = h["leads"] + w
        gap = total - h["priced"]
        assert gap == 3
        lower = gap if p == 1 else groups.count("partial")
        discovery.update(ordinary=h["leads"], watches=w, priced=h["priced"], gap=gap,
                         partial_batches=groups.count("partial"), full_ordinary=groups.count("ok"),
                         parse_gap_min=lower, reconciliation_max=gap-lower, reads=h["reads"],
                         listings=2, gecko=pages, dex_batches=n+w)
        by_arm[arm].update(requested=total, priced=h["priced"])
        reasons = []
        for s, row in enumerate(cycle["rows"], 1):
            j = (p-1)*3 + s-1
            diag, meta = detail["diagnostics"][j], detail["details"][j]
            assert row["slot"] == s and row["selected"] is True and row["started"] is False
            assert meta["measures"] is None and diag["faults"] == 0 and len(diag["votes"]) == 12
            assert sum(diag["votes"].values()) == diag["yes"]
            first = row["coin"] not in seen
            seen.add(row["coin"])
            pairs.add((row["coin"], row["pool"]))
            label = diag["reason"]
            assert (label == "repeat") == (not first)
            assert row["preflight"] is {"repeat": None, "assigned": True, "safety_refused": False}[label]
            flags = {k for k, v in diag["flags"].items() if v}
            outcomes[label] += 1
            by_arm[arm][label] += 1
            if diag["chart_ready"]:
                chart[label] += 1
            attempt = row["attempt"]
            assert meta["dispatches"] == int(label == "assigned")
            assert (attempt is None) == (label != "assigned")
            if not first:
                assert not diag["flags"] and not diag["rug"]
                reasons.append("repeat")
            elif label == "safety_refused":
                assert flags == {"report"} and diag["rug"]
                reasons.append("+".join(diag["rug"]))
            else:
                assert flags == set("report mint usd_mark rate migration safety macro recent_sale tape_checked".split())
                assert not diag["rug"] and attempt["event"] == "entry_refused"
                assert (attempt["method"], attempt["bps"]) == {"A": ("order", 74), "B": ("build", 75)}[arm]
                if (p, 0) not in expected_requests:
                    expected_requests.append((p, 0))
                expected_requests.append((p, s))
                refusals[attempt["reason"]] += 1
                reasons.append(attempt["reason"])
        events.append(dict(position=p, arm=arm, ordinary=h["leads"], watches=w, priced=h["priced"], slots=reasons))

    assert len(seen) == len(pairs) == 8 and outcomes == {"assigned": 5, "safety_refused": 3, "repeat": 28}
    assert chart == {"repeat": 13, "assigned": 1}
    assert refusals == {"entry_response": 1, "entry_route_refused": 1, "entry_wrong_pool": 1, "entry_impact": 2}
    assert Counter(slot for e in events for slot in e["slots"] if "refused" in slot and not slot.startswith("entry_")) == {
        "largest_refused+lp_lock_refused": 2, "contract_refused": 1}
    assert discovery["ordinary"] == 707 and discovery["priced"] == 673
    assert discovery["partial_batches"] == 24 and discovery["parse_gap_min"] == 25
    assert [(r["position"], r["slot"]) for r in detail["requests"]] == expected_requests
    for request in detail["requests"]:
        pos, slot = request["position"], request["slot"]
        cycle = obs["cycles"][pos-1]
        assert cycle["screen_us"] <= request["us"] <= cycle["review_us"]
        assert request["kind"] == ("entry" if slot else "price")
        if slot:
            m = detail["details"][(pos-1)*3 + slot-1]
            assert m["begin_ns"] <= request["ns"] <= m["finish_ns"] <= m["review_ns"]
    assert detail["counts"] == dict(dex_quotes=discovery["dex_batches"], listing=discovery["listings"],
                                     gecko_lists=discovery["gecko"], price=4, entry=5, macro=8,
                                     migration=5, mint=4, rug=8, sales=5)
    return dict(screens=len(events), partial=len(events), unknown=0, held=0, http_200=sum(detail["counts"].values()),
                discovery=dict(discovery), distinct_coins=len(seen), distinct_markets=len(pairs),
                outcomes=dict(outcomes), entry_refusals=dict(refusals), chart_ready=dict(chart),
                by_arm={k:dict(by_arm[k]) for k in sorted(by_arm)}, events=events)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
