"""Bind supplied pre-request cuts to original rows. No provider or price inference."""
from hashlib import sha256
import json
import re


INPUTS = ("position", "slot", "reason", "flags", "rug", "method", "bps",
          "features", "target_8", "target_10", "gas_micro")
META = ("position", "assigned_slots", "screen_us", "screen_ns", "enrolled_us", "enrolled_ns")


def _wire(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=1, allow_nan=False)
            + "\n").encode("ascii")


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _records(p, rows, diagnostics):
    records = []
    for i, row in enumerate(rows, 1):
        d = next(diagnostics)
        _need(type(d["position"]) is type(d["slot"]) is type(row["slot"]) is int
              and (d["position"], d["slot"]) == (p, i) and row["slot"] == i, "diagnostic order")
        records.append(dict(original=dict(row, attempt=None), inputs={k: d[k] for k in INPUTS}))
    return records


def make_cuts(envelope, detail, registration_sha):
    """Synthetic cases only. Create detached copies and fill detail['cuts'] in place."""
    cuts, detail["cuts"] = [], []
    diag, previous = iter(detail["diagnostics"]), registration_sha
    for c in envelope["cycles"]:
        if c["rows"] is None or c.get("enrolled_us") is None:
            break
        p = c["position"]
        view = {k: c[k] for k in META}
        view.update(previous=previous, original=_records(p, c["rows"], diag))
        raw = _wire(view)
        cuts.append(json.loads(raw))
        previous = sha256(raw).hexdigest()
        detail["cuts"].append(dict(position=p, digest=previous))
    return cuts


def check_cuts(envelope, detail, registration_sha, cuts):
    """Check decoded cuts in original order, after the independent twelve-position ledger check."""
    try:
        return _verify(envelope, detail, registration_sha, cuts)
    except (KeyError, IndexError, AttributeError, TypeError, StopIteration) as exc:
        raise ValueError("missing cut fields") from exc


def _verify(envelope, detail, prior, cuts):
    _need(type(prior) is str and re.fullmatch("[a-f0-9]{64}", prior), "registration digest")
    _need(type(envelope["cycles"]) is list and len(envelope["cycles"]) == 12, "position count")
    _need(type(cuts) is type(detail["cuts"]) is list and len(cuts) == len(detail["cuts"]) <= 12,
          "cut count")
    stop = detail["halt"]["position"] if detail["halt"] else 13
    diag = iter(detail["diagnostics"])
    unsealed, interrupted = [], []
    for p, c in enumerate(envelope["cycles"], 1):
        rows = c["rows"]
        if p > len(cuts):
            if rows is not None:
                _need(p == stop, "missing original cut")
                unsealed.append(p)
            continue
        cut = cuts[p-1]
        _need(p <= stop and type(cut["position"]) is int and cut["position"] == p,
              "cut after stop or reordered")
        source = c
        if rows is None:
            # The rescue path drops cycle clocks. Recover recorded clocks only from
            # the independently supplied cut and never promote this interrupted position.
            retained = detail["screens"][p-1]
            _need(p == stop and retained["actual_late_us"] >= envelope["until_us"], "cut on missing")
            rows = retained["interrupted_known_rows"]
            source = cut
            interrupted.append(p)
        expected = {k: source[k] for k in META}
        expected.update(previous=prior, original=_records(p, rows, diag))
        _need(_wire(cut) == _wire(expected), "cut does not match original and inputs")
        slots = [row["slot"] for row in rows if row["preflight"] is True]
        _need(_wire(cut["assigned_slots"]) == _wire(slots), "assignment order changed")
        for unit in ("us", "ns"):
            start, at = cut["screen_"+unit], cut["enrolled_"+unit]
            _need(type(start) is type(at) is int and 0 <= start <= at, "cut clocks")
            if c["rows"] is not None:
                _need(at <= c["review_"+unit], "cut after review")
        _need(envelope["start_us"] <= cut["screen_us"] < envelope["until_us"], "screen window")
        prior = sha256(_wire(cut)).hexdigest()
        _need(_wire(detail["cuts"][p-1]) == _wire(dict(position=p, digest=prior)), "cut seal")
    marker = object()
    _need(next(diag, marker) is marker, "extra diagnostics")
    for req in detail["requests"]:
        if req["kind"] == "price":
            continue
        p = req["position"]
        _need(1 <= p <= len(cuts), "route without prior cut")
        cut = cuts[p-1]
        _need(req["slot"] in cut["assigned_slots"] and req["us"] >= cut["enrolled_us"]
              and req["ns"] >= cut["enrolled_ns"], "request before or outside cut")
    return dict(verified=len(cuts), interrupted=interrupted, unsealed=unsealed, terminal=prior)


def proof():
    """A known empty position, two recorded originals, then an explicit interruption."""
    from copy import deepcopy
    prior = "a"*64
    cycles = [dict(position=p, rows=None, screen_us=None, review_us=None) for p in range(1, 13)]
    e = dict(cycles=cycles, start_us=1, until_us=900_000_001)
    d = dict(diagnostics=[], screens=[], halt=dict(position=3, reason="time"), requests=[])
    for p in (1, 2, 3):
        t = 30_000_000*(p-1)+1
        rows = [] if p == 2 else [dict(slot=1, coin=(p+1)//2, pool=(p+1)//2, amount=600000,
                                       selected=True, preflight=True, started=False, attempt=None)]
        cycles[p-1].update(screen_us=t, screen_ns=t*1000, enrolled_us=t+1, enrolled_ns=(t+1)*1000,
                           review_us=t+3, review_ns=(t+3)*1000, assigned_slots=[1] if rows else [], rows=rows)
        d["screens"].append(dict(position=p))
        if rows:
            d["diagnostics"].append(dict(position=p, slot=1, reason="assigned", flags={}, rug=[],
                                         method="order", bps=74, features={}, target_8=600000,
                                         target_10=750000, gas_micro=20000, votes={}))
    d["requests"].append(dict(kind="entry", position=1, slot=1, us=3, ns=3000))
    cuts = make_cuts(e, d, prior)
    cycles[0]["rows"][0]["attempt"] = dict(uninterpreted=True)
    _need(check_cuts(e, d, prior, cuts)["verified"] == 3, "positive")
    checks = 1
    for obj, key, bad in ((cuts[0], "previous", "0"*64), (cuts[1], "previous", prior),
                          (cuts[2]["original"][0]["original"], "attempt", {}),
                          (d["diagnostics"][0], "target_10", 500000),
                          (d["diagnostics"][1], "position", 1), (d["cuts"][2], "digest", prior),
                          (cycles[0], "assigned_slots", []), (cycles[0]["rows"][0], "pool", 5),
                          (d["requests"][0], "us", 1), (d["requests"][0], "ns", 1999),
                          (d["requests"][0], "slot", 2)):
        original = obj[key]
        obj[key] = bad
        try:
            check_cuts(e, d, prior, cuts)
        except ValueError:
            checks += 1
        else:
            raise ValueError("altered cut admitted")
        finally:
            obj[key] = original
    d["screens"][2].update(actual_late_us=e["until_us"], interrupted_known_rows=deepcopy(cycles[2]["rows"]))
    cycles[2] = dict(position=3, rows=None, screen_us=None, review_us=None)
    d["diagnostics"][1]["interrupted"] = True
    _need(check_cuts(e, d, prior, cuts)["interrupted"] == [3], "late receipt not preserved")
    return dict(checks=checks+1, decision="The pre-request chain binds original rows and source order. "
                "A later attempt is excluded from the cut. An interrupted position remains held.")
