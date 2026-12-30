"""Synthetic monitor expectations. apply() accepts two already isolated pure callables."""
from copy import deepcopy
from pathlib import Path
import runpy

S = runpy.run_path(str(Path(__file__).with_name("stall.py")))
need = S["need"]
FLAG, CAP = "fixed_reference", "reference_fresh_until"


def cases(row):
    selected = row | {FLAG:True, CAP:1030.}
    later = selected | {"quote_at":1005.,"exit_quote_at":1006.,"at":1007.}
    funded = row | {"reference_only":False}
    older = funded | {"quote_at":965.,"exit_quote_at":966.,"at":967.}
    refused = {k:v for k,v in row.items() if k not in ("quote_at","exit_quote_at","quote_check")}
    refused.update(quote_coverage=False,quote_status="Missing full entry and exit quotes")
    # Each tuple gives absolute expected deadline and completed count at publication.
    yield "ordinary_fallback", [row], 1061., 1
    yield "ordinary_funded", [funded], 1061., 1
    yield "ordinary_failed", [refused], 0, 0
    yield "selected_only", [selected], 1030., 1
    yield "selected_exact", [later | {CAP:1034.}], 1034., 1
    yield "selected_future", [later | {CAP:1034.125}], 1034.125, 1
    yield "mint_ceiling", [selected | {CAP:1031.}], 1031., 1
    yield "monotonic_advance", [selected | {CAP:1000.}], 1000., 1
    yield "mixed_ordinary_wins", [selected, funded], 1061., 2
    yield "mixed_reordered", [funded, selected], 1061., 2
    yield "mixed_already_expired", [older, selected], 1030., 2
    yield "mixed_rejected", [selected, refused], 1030., 1
    yield "two_selected", [selected, selected | {CAP:1029.}], 1030., 2
    yield "two_selected_reversed", [selected | {CAP:1029.}, selected], 1030., 2
    yield "missing_cap", [row | {FLAG:True}], None, None
    yield "missing_marker", [row | {CAP:1030.}], None, None
    yield "rejected_with_cap", [refused | {FLAG:True,CAP:1030.}], None, None
    yield "mixed_invalid", [funded, row | {FLAG:True}], None, None
    yield "funded_marker", [selected | {"reference_only":False}], None, None
    yield "wrong_mode", [selected | {"reference_only":1}], None, None
    yield "missing_mode", [{k:v for k,v in selected.items() if k!="reference_only"}], None, None
    yield "cap_over_mint_max", [selected | {CAP:1031.125}], None, None
    yield "fake_full_leg_ttl", [selected | {CAP:1061.}], None, None
    for i,value in enumerate((None,0,1,False,1.,"true",[],{})):
        yield f"bad_marker_{i}", [selected | {FLAG:value}], None, None
    for i,value in enumerate((None,True,False,0.,-1.,"1030",[],{},float("nan"),float("inf"),
                              -float("inf"),1061.125)):
        yield f"bad_cap_{i}", [selected | {CAP:value}], None, None


def apply(summarize, validate, *, original=False):
    e = S["environment"]()
    row = S["fixture"](e)
    health = dict(e,validated_monitor=validate)
    S["select"](health,"core/health","_integer _fresh _quote_state")
    samples, labels, rejected, discrepancies = [], [], [], []
    for name, rows, until, complete in cases(row):
        status = S["status"](e,rows)
        old = status.pop("quote_monitor")
        prior = deepcopy(status)
        m = summarize(status)
        need(status == prior, name+" mutated")
        expected = {} if until is None else old | {"fresh_until":until}
        if m!=expected:
            discrepancies.append(name)
        if original:
            need(m==old and m, name+" frozen")
            m = expected    # Prospective display check only. No claim of a corrected producer.
        else:
            need(m==expected, name)
        if not m:
            rejected.append(name)
            if not original:
                need(not validate(status | {"quote_monitor":old}), name+" old monitor accepted")
            continue
        need(m["complete"]==complete and m["requested"]==len(rows) and
             m["failed"]==len(rows)-complete and len(m)==7 and not {FLAG,CAP}&m.keys(),name+" counts")
        status["quote_monitor"] = m
        if not original:
            need(validate(status)==m, name+" did not round-trip")
            fake = m | {"fresh_until":float(m["fresh_until"])+.125}
            need(not validate(status | {"quote_monitor":fake}), name+" forged aggregate")
            state = health["_quote_state"](status,1034.,True,True,True,False)
            need(state==("failed" if not complete else "expired" if until<1034. else "recent"),
                 name+" health")
        samples.append((status,1034.))
        labels.append((name,until,complete))
    # Omission of the monitor by the server cannot assert current quote validity.
    samples.append((dict(cycle=7,at=1034.,scans=[row]),1034.))
    outputs = S["browser"](samples)
    for (name,until,complete),display in zip(labels,outputs):
        need(display["count"]==complete,name+" browser count")
        if complete:
            phrase = ("All recorded pairs expired." if until<1034. else
                      "Latest pair expires now." if until==1034. else "Latest pair expiry still ahead.")
            need(phrase in display["note"], name+" browser deadline")
    need("Current validity unknown." in outputs[-1]["note"], "missing public monitor")
    return dict(valid=len(labels),rejected=len(rejected),browser=len(samples),
                discrepancies=len(discrepancies))


def verify():
    e = S["environment"]()
    result = apply(e["summarize_quotes"],e["validated_monitor"],original=True)
    need(result["discrepancies"]>0, "frozen gap no longer reproduced")
    return result


if __name__ == "__main__":
    print(verify())
