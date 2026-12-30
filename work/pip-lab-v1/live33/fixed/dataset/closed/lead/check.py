"""Reconcile the original discovery slots and independent transport totals."""
from collections import Counter
import json


def need(ok):
    if not ok:
        raise AssertionError("closed discovery reconciliation")


def check(files):
    d = json.loads(files["Detail.json"])
    obs = json.loads(files["Observations.json"])
    reg = json.loads(files["Research.json"])
    screens, rows, flags = d["screens"], obs["cycles"], d["diagnostics"]
    need(len(screens) == len(rows) == 12 and len(flags) == 36)
    need(obs["start_us"] == reg["sealed_us"]+5_000_000 == reg["start_us"])
    need(obs["until_us"] == reg["start_us"]+1_800_000_000 == reg["until_us"])
    source, expected = Counter(), Counter()
    groups = []
    for p, (screen, cycle) in enumerate(zip(screens, rows, strict=True), 1):
        h = screen["health"]
        need(screen["position"] == h["position"] == cycle["position"] == p)
        need(h["slots"] == "1,2,3" and h["ranked"] == h["selected"] == len(cycle["rows"]) == 3)
        need(h["state"] == h["quote_1"] == h["quote_2"] == "partial")
        need(h["invalid"] == h["expired"] == 0 and h["profiles"] == h["boosts"] == "ok")
        need(h["new_pools"] in ("deferred", "ok") and h["trending_pools"] in ("cached","deferred","ok"))
        regular = (h["leads"]+29)//30
        watch = int(h["watch_ids"] > 0)
        need((regular == 3 and h["quote_3"] == "ok") or (regular == 2 and "quote_3" not in h))
        need(h["quotes"] == regular+watch and h["watch"] == ("ok" if watch else "idle"))
        # A watched token can be priced by a batch and still withheld by the watch merge.
        combined = h["leads"] + h["watch_ids"]
        need(combined - h["priced"] == 3)
        fresh = sum(h[v] == "ok" for v in ("new_pools","trending_pools"))
        need(h["reads"] == 2+fresh+regular+watch)
        expected.update(listing=2, gecko_lists=fresh, dex_quotes=regular+watch)
        source.update(leads=h["leads"], watch_appearances=h["watch_ids"], priced=h["priced"],
                      reads=h["reads"], regular_batches=regular, watch_batches=watch,
                      partial_batches=2, cached=int(h["trending_pools"] == "cached"),
                      deferred=sum(h[k] == "deferred" for k in ("trending_pools","new_pools")))
        local = [f for f in flags if f["position"] == p]
        need([f["slot"] for f in local] == [1,2,3])
        n = sum(f["reason"] == "assigned" for f in local)
        observed = [r for r in d["requests"] if r["position"] == p]
        need([r["kind"] for r in observed] == (["price"] + ["entry"]*n if n else []))
        need([r["slot"] for r in observed if r["kind"] == "entry"] ==
             [f["slot"] for f in local if f["reason"] == "assigned"])
        # A numerical reconciliation of this window only. There is no per-market
        # request log for the screening providers.
        expected.update(rug=sum(f["flags"].get("report", False) for f in local),
                        migration=sum(f["flags"].get("migration", False) for f in local),
                        sales=sum(f["flags"].get("recent_sale", False) for f in local),
                        mint=int(n > 0), price=int(n > 0), macro=2*int(n > 0), entry=n)
        if p%4 == 0:
            block = json.loads(files[f"Round{p//4}.json"])
            need(block["cycles"] == rows[p-4:p] and block["halt"] is None)
            need(block["requests"] == [r for r in d["requests"] if p-4 < r["position"] <= p])
            outcomes = Counter(f["reason"] for f in flags if p-4 < f["position"] <= p)
            groups.append(dict(round=p//4, rows=sum(outcomes.values()), repeats=outcomes["repeat"],
                               safety_refused=outcomes["safety_refused"], assigned=outcomes["assigned"],
                               recorded_dispatches=len(block["requests"])))
    missing = source["leads"] + source["watch_appearances"] - source["priced"]
    need((source["leads"],source["watch_appearances"],source["priced"],missing) == (707,2,673,36))
    need(d["counts"] == dict(expected) and d["statuses"] == {k+"_200":n for k,n in expected.items()})
    need(not d["guard"] and not d["problems"] and sum(expected.values()) == 102)
    # No response timestamps are exposed by a start record. A 200 count cannot
    # by itself prove that the body, pool, minimum or exit validated.
    need(all(set(r) == {"position","slot","us","ns","kind"} for r in d["requests"]))
    need(all(rec["measures"] is None for rec in d["details"]))
    need(len(d["requests"]) == 9 and expected["sales"] == 5 and "sale" not in d["counts"])
    return dict(discovery=dict(source, unretained=missing,
                regular_shortfall_bounds=[missing-source["watch_appearances"], missing]),
                groups=groups, status_200_by_category=dict(expected), all_statuses=expected.total(),
                starts_with_clocks=len(d["requests"]), other_starts=expected.total()-len(d["requests"]),
                route_receipt_timestamps=0, paired_measurements=0, screening_sale_history=expected["sales"],
                exit_attempts=0)
