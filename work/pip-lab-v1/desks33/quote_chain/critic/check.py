"""Challenge the quote-chain boundary. All records are invented in memory."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy


def _mixed_clocks(row):
    sent = row.entry.send
    def mark(wall_ms, elapsed_ms):
        return sent[0] + wall_ms * 10**6, sent[1] + elapsed_ms * 10**6
    timeline = (sent, mark(5500, 50), mark(6000, 6000), mark(11500, 6500),
                mark(11600, 11600), mark(11700, 11700))
    intervals = [max(b[0]-a[0], b[1]-a[1]) for a, b in zip(timeline, timeline[1:])]
    assert [last-first for first, last in zip(sent, timeline[-1])] == [11_700_000_000]*2
    assert sum(intervals[:3]) == 16_950_000_000 and sum(intervals) == 22_150_000_000
    return row._replace(entry=row.entry._replace(done=timeline[1]),
                        sale=row.sale._replace(send=timeline[2], done=timeline[3]),
                        review=timeline[4], published=timeline[5])


def _prior():
    folder = Path(__file__).resolve().parents[2] / "route_roles"
    def pinned(name, digest):
        path = folder / name
        assert sha256(path.read_bytes()).hexdigest() == digest
        return runpy.run_path(str(path))
    old = pinned("roles.py", "8e3e26ff473e9b6b2650a1de805881841dbd1582c4ca37879d94e661dcca6682")
    before = pinned("examples.py", "aaa66b2edb9424903a574871dfb4a307a1fce672ff89c77a6573769ad9bb5107")
    clean = before["fixture"](old)
    a = clean._replace(sale=clean.sale._replace(nominal_raw=614547, minimum_raw=609999))
    b = clean._replace(entry=clean.entry._replace(impact_pct="0.25"),
                       risk=clean.risk._replace(no_adverse=False))
    hybrid = a._replace(sale=b.sale)
    assert a != b and hybrid == clean
    assert a.sale.minimum_raw - sum(a.fees_micro) == 569999
    assert b.sale.minimum_raw - sum(b.fees_micro) == 570000
    def slow(mark):
        return mark[0], mark[1] + 7_000_000_000
    drift = clean._replace(sale=clean.sale._replace(send=slow(clean.sale.send), done=slow(clean.sale.done)),
                           review=slow(clean.review), published=slow(clean.published))
    results = [old["assess"](case) for case in (a, b, hybrid, drift, _mixed_clocks(clean))]
    assert [r["intersection"] for r in results] == ["held", "held", "supported", "supported", "supported"]
    assert results[0]["unwind"]["state"] == "held" and results[1]["risk"]["state"] == "held"
    assert all(r["approval"] is False and r["live_authority"] is False for r in results)
    return dict(previous_held_sources=2, previous_supported_hybrid=True, previous_supported_drift=True,
                previous_supported_alternating_clock=True, end_ms=11700, charged_sale_ms=16950,
                charged_publication_ms=22150)


def _invent(b):
    """A new *fictional* history. Never regenerate a commitment to test a later edit."""
    bare = b.anchor._replace(freeze_digest=None)
    raw = json.dumps((b.snapshot, b.trace, bare), separators=(",", ":")).encode("ascii")
    return b._replace(anchor=bare._replace(freeze_digest=sha256(raw).hexdigest()))


def _source(b, snapshot, **changes):
    entry, sale = b.trace
    trace = (entry._replace(leg=snapshot.entry), sale._replace(leg=snapshot.sale))
    a = b.anchor._replace(review=snapshot.review, published=snapshot.published, **changes)
    return _invent(b._replace(snapshot=snapshot, anchor=a, trace=trace))


def _prefix(b):
    x = b.snapshot
    w, m = x.screen
    # The two endpoints agree, yet 190ms + 199ms must be charged before entry.
    lag = x._replace(begin=(w+190_000_000, m+1_000_000))
    yield _source(b, lag, ttl_ns=2_550_000_000), "source_expired"
    for wall, elapsed in ((50, 150), (150, 50), (-20, 30), (30, -20)):
        yield _source(b, x, origin=(w+wall*10**6, m+elapsed*10**6)), "clock_invalid"


def _replay_first(fixture):
    path = Path(__file__).resolve().parents[1] / "before-origin.py.txt"
    assert sha256(path.read_bytes()).hexdigest() == "01ad68a75b5d6a661224a08342c5dbe1c89793dc7578aff95b91c546e0ef9a34"
    original = runpy.run_path(str(path))
    outcomes = [original["review"](record) for record, _ in _prefix(fixture(original))]
    assert len(outcomes) == 5
    assert all(v["intersection"] == "supported" and v["approval"] is False
               and v["live_authority"] is False for v in outcomes)
    return len(outcomes)


def _life_limit(fixture):
    folder = Path(__file__).resolve().parents[1]
    # _limits takes the smaller of the 30 s mint and 60 s price lives after age.
    adapter = (folder.parents[1] / "live33/fixed/validation/sixty/adapter.py").read_bytes()
    assert sha256(adapter).hexdigest() == "55d61625b77771b67eb309311207d3ec64a98672645d647ef07590885e01b69e"
    assert b"((p.mint_clock,30),(p.price_clock,60))" in adapter and b"life=min(one-early,two-late)" in adapter
    limit = min(30, 60)*10**9
    path = folder / "before-life-limit.py.txt"
    assert sha256(path.read_bytes()).hexdigest() == "2e67b3400f66e61d6699150c36449a810b5492bc72aa6ff5213349a69e83c1f4"
    old = runpy.run_path(str(path))
    b = fixture(old)
    for ttl in (limit, limit+1):
        v = old["review"](_source(b, b.snapshot, ttl_ns=ttl))
        assert v["intersection"] == "supported" and v["approval"] is False and v["live_authority"] is False
    return limit


def check(api, fixture):
    result = _prior()
    result["earlier_prefix_false_supports"] = _replay_first(fixture)
    b = fixture(api)
    assert b == _invent(b)
    x, a, (entry, sale) = b
    totals, by_prior, failures = Counter(), Counter(), []
    def challenge(name, attempt, expected="withheld", reason=None):
        v = api["review"](attempt)
        assert api["review"](attempt) == v, name
        assert v["approval"] is False and v["live_authority"] is False and v["verified_trades"] == 0
        assert v["prior"] == api["previous"](attempt.snapshot)["intersection"], name
        states = (v["prior"], v["chain"])
        assert v["intersection"] == next(s for s in ("held", "unknown", "supported") if s in states), name
        if expected == "withheld":
            correct = v["intersection"] in ("held", "unknown")
        else:
            correct = expected == v["intersection"]
        if not correct or reason is not None and reason != v["reason"]:
            failures.append((name, v["reason"], v["intersection"]))
        totals[name.split("/")[0]] += 1
        by_prior[states[0], v["intersection"]] += 1

    challenge("positive/unaltered", b, "supported")
    # Two independently refused histories, with one reverse leg projected into the other.
    low = _source(b, x._replace(sale=x.sale._replace(nominal_raw=614547, minimum_raw=609999)))
    adverse = _source(b, x._replace(entry=x.entry._replace(impact_pct="0.25"),
                                    risk=x.risk._replace(no_adverse=False)), series=9)
    adverse = _invent(adverse._replace(trace=tuple(t._replace(series=9) for t in adverse.trace)))
    challenge("prior/below", low, "held")
    challenge("prior/adverse", adverse, "held")
    hybrid = low._replace(snapshot=low.snapshot._replace(sale=adverse.snapshot.sale))
    assert hybrid.snapshot == x
    challenge("mix/view_only", hybrid, "held", "unbound_leg")
    challenge("mix/spliced_edge", hybrid._replace(trace=(entry, adverse.trace[1])), "held", "different_attempt")
    challenge("mix/relabelled_edge", hybrid._replace(trace=(entry, sale)), "held", "changed_closure")
    challenge("mix/relabelled_risk", adverse._replace(snapshot=x, trace=(entry, sale), anchor=a._replace(
        freeze_digest=adverse.anchor.freeze_digest)), "held", "changed_closure")
    # If independent custody is lost completely, a replacement history can equal the control.
    assert _invent(hybrid._replace(trace=(entry, sale))) == b
    for field, bad in (("series", 9), ("attempt", 2), ("revision", 4), ("clock_id", 9),
                       ("request_id", entry.request_id), ("parent_id", None), ("route", entry.route),
                       ("side", "entry"), ("attempt", True), ("route", float(sale.route))):
        changed = sale._replace(**{field: bad})
        challenge("mix/"+field+str(bad), _invent(b._replace(trace=(entry, changed))), "held")
    retry = b._replace(anchor=a._replace(attempt=2), trace=tuple(t._replace(attempt=2) for t in b.trace))
    challenge("mix/all_retry", _invent(retry), "held")
    for i, events in enumerate(((sale, entry), (entry, entry), (sale, sale), (entry, entry, sale),
                                (entry, sale, sale), [entry, sale], (), (entry,), (sale,), None)):
        challenge("history/"+str(i), b._replace(trace=events))
    for key, val in (("closed", False), ("closed", 1), ("total", 3), ("total", 2.0),
                     ("attempt", True), ("minimum", a.minimum-1), ("freeze_digest", "0"*64),
                     ("resolution_ns", True), ("ttl_ns", 0), ("origin", x.sale.send),
                     ("review", x.published), ("published", x.review)):
        challenge("closure/"+key, b._replace(anchor=a._replace(**{key: val})), "held")
    for key in ("freeze_digest", "origin", "resolution_ns", "ttl_ns", "closed"):
        challenge("missing/"+key, b._replace(anchor=a._replace(**{key: None})), "unknown")
    challenge("missing/anchor", b._replace(anchor=None), "unknown")
    for field in x.baseline._fields:
        for bad in (None, {"yes":9, "faults":1}.get(field, False)):
            alt = x._replace(baseline=x.baseline._replace(**{field:bad}))
            challenge("prior/"+field+str(bad), _source(b, alt), "unknown" if bad is None else "held")
    for field in ("entry", "sale", "baseline", "risk", "fees_micro", "rate"):
        challenge("prior/absent_"+field, _source(b, x._replace(**{field:None})))
    for new_amount in (a.minimum-1, a.minimum+1, x.entry.nominal_raw):
        changed = x.sale._replace(request_raw=new_amount, input_raw=new_amount)
        challenge("lot/input"+str(new_amount), _source(b, x._replace(sale=changed)), "held")
    for record, reason in _prefix(b):
        challenge("clock/"+reason, record, "held", reason)
    mixed = _source(b, _mixed_clocks(x), ttl_ns=30_000_000_000)
    challenge("clock/alternating", mixed, "held", "pair_expired_by_sale")
    # Without a trusted skew tolerance, disagreement alone does not imply expiry.
    slow = lambda pair: (pair[0], pair[1]+7_000_000_000)
    skew = x._replace(sale=x.sale._replace(send=slow(x.sale.send), done=slow(x.sale.done)),
                      review=slow(x.review), published=slow(x.published))
    challenge("clock/skew_short", _source(b, skew), "held", "source_expired")
    challenge("positive/skew_long", _source(b, skew, ttl_ns=10_000_000_000), "supported")
    for delta in (-1, 0, 1):
        altered = _source(b, x, ttl_ns=2_550_000_000+delta)
        challenge(("clock/" if delta < 0 else "positive/")+"boundary"+str(delta),
                  altered, "held" if delta < 0 else "supported")
    limit = _life_limit(fixture)
    result["previously_supported_above_mint_ns"] = limit+1
    challenge("positive/mint_ceiling", _source(b, x, ttl_ns=limit), "supported")
    challenge("clock/mint_ceiling_plus_one", _source(b, x, ttl_ns=limit+1), "held", "life_exceeds_mint_limit")
    assert not failures, failures
    assert not by_prior["held","supported"] and not by_prior["unknown","supported"]
    assert fixture(api) == b
    return dict(**result, controls=dict(totals), revised_checks=sum(totals.values()),
                held_priors=sum(n for (p,_), n in by_prior.items() if p=="held"),
                unknown_priors=sum(n for (p,_), n in by_prior.items() if p=="unknown"),
                supported_intersections=by_prior["supported","supported"],
                promoted_priors=0, mixed_supported=0, approvals=0)
