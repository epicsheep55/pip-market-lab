"""Independent anonymous occurrence bounds, CPython 3.12 -B -I -S, no app imports."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

FIXED = Path(__file__).resolve().parents[3]
STUDY = FIXED / "operator/study"


def pinned(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest
    return data


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    seals = json.loads(pinned(STUDY / "Seals.json",
        "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"))
    records = {k:json.loads(pinned(STUDY / "one" / k, h)) for k,h in seals.items()}
    pre, obs, detail = (records[k+".json"] for k in ("Research","Observations","Detail"))
    ledger, calls, previous = [], [], seals["Research.json"]
    for i in range(1,4):
        key = f"Round{i}.json"
        item = records[key]
        assert item["previous"] == previous and item["halt"] is None
        previous = seals[key]
        ledger.extend(item["cycles"])
        calls.extend(item["requests"])
    assert detail["terminal"] == previous and detail["halt"] is None
    assert ledger == obs["cycles"] and calls == detail["requests"] and len(ledger) == 12
    release = pinned(STUDY/"release.py", pre["code"]).decode("utf-8-sig")
    manifest = json.loads(pinned(FIXED/"operator/trial02.json", pre["trial"]))
    feeds = pinned(FIXED/"operator/trial02/data/feeds.py",manifest["data/feeds.py"]).decode("utf-8-sig")
    discover = pinned(FIXED/"opportunity/discovery/discover.py", pre["pins"]["discover"]).decode("utf-8-sig")
    assert "new=c.mint not in self.coins" in release and "if new and not held:first.append(slot)" in release
    assert "self.launches = f.LaunchQueue()" in discover and "mints = list(dict.fromkeys" in discover
    assert "self.health[\"priced\"] = len(quotes)" in discover and "funded_search=False" in discover
    assert "if len(unique) == 30:" in feeds and "dict.fromkeys(self._trending_ids" in feeds
    assert 'self._trending_ids = tuple(mints)' in feeds and 'self._trending_ids = ()' in feeds

    keys = {(p,s) for p in range(1,13) for s in range(1,4)}
    def rows(name):
        index = {(v["position"],v["slot"]):v for v in detail[name]}
        assert set(index) == keys and len(detail[name]) == len(keys)
        return index
    diag, measures = rows("diagnostics"), rows("details")
    counts, pairs, repeats, reasons, cached = (Counter() for _ in range(5))
    fresh, prices, absent, unseen = [], [], [], []
    requested = 0
    for p, (cycle, screen) in enumerate(zip(ledger,detail["screens"],strict=True),1):
        h = screen["health"]
        assert cycle["position"] == screen["position"] == h["position"] == p
        assert pre["start_us"] <= cycle["screen_us"] <= cycle["review_us"] < pre["until_us"]
        assert h["expired"] == h["invalid"] == 0 and h["state"] == "partial"
        assert h["ranked"] == h["selected"] == 3 and h["slots"] == "1,2,3"
        assert [v["slot"] for v in cycle["rows"]] == [1,2,3]
        assert len({v["coin"] for v in cycle["rows"]}) == 3
        if p <= 9:
            assert h["trending_pools"] == ("ok" if p == 1 else "cached")
            if p == 1:
                assert h["new_pools"] == "deferred" and h["leads"] == 63
        n_new = 0
        for row in cycle["rows"]:
            coin, pool, s = row["coin"], row["pool"], row["slot"]
            assert type(coin) is type(pool) is int and row["selected"] is True
            item, measure = diag[p,s], measures[p,s]
            why = item["reason"]
            assert measure["measures"] is None
            assert (why == "repeat") == (coin in counts)
            if coin in counts:
                repeats[s] += 1
                assert row["preflight"] is None and not item["flags"] and not measure["dispatches"]
            else:
                n_new += 1
                assert row["preflight"] is (why=="assigned")
            if why == "assigned":
                assert row["attempt"]["event"] == "entry_refused" and measure["dispatches"] == 1
            else:
                assert row["attempt"] is None
            reasons[why] += 1
            counts[coin] += 1
            pairs[coin,pool] += 1
            if p <= 9:
                cached[coin] += 1
        fresh.append(n_new)
        prices.append(h["priced"])
        requested += h["leads"] + h["watch_ids"]
        absent.append(h["leads"]+h["watch_ids"]-h["priced"])
        unseen.append(h["priced"]-len(counts))

    assert len(counts) == len(pairs) == len({pool for _,pool in pairs}) == 8
    freq = sorted(counts.values(),reverse=True)
    assert freq == [12,8,7,3,3,1,1,1]
    assert fresh == [3,0,1,1,0,0,1,0,0,1,1,0] and repeats == {1:11,2:10,3:7}
    assert reasons == dict(repeat=28,safety_refused=3,assigned=5)
    assert prices == [60]*9+[44,44,45] and requested == 709 and absent == [3]*12
    assert sum(unseen) == 607
    # Cold first screen. At least 63 - 2*30 trend IDs recur across the cached run.
    # Repeated inputs beyond the selected repeats are minimized by maximum overlap.
    top = sorted(cached.values(),reverse=True)[:3]
    assert top == [9,7,6]
    extra = 9*3 - sum(top)
    unpicked = sum(prices)-counts.total()
    return dict(selected=counts.total(), unique_selected=len(counts), revisited=sum(v>1 for v in freq),
                repeats=repeats.total(), repeat_by_slot=list(repeats[s] for s in (1,2,3)),
                first_by_screen=fresh, all_repeat_screens=fresh.count(0), outcomes=dict(reasons),
                input_appearances=requested, distinct_input_bounds=[63, requested-repeats.total()-extra],
                absent_from_priced=sum(absent), priced=sum(prices), unselected=unpicked,
                distinct_priced_bounds=[max(prices),sum(prices)-repeats.total()],
                never_selected_distinct_bounds=[max(prices)-len(counts),unpicked],
                unseen_through_screen_lower=sum(unseen), unseen_by_screen_lower=unseen,
                eligible_alternatives=None)


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
