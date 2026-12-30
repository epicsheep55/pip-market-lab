"""Five invented PIP-122 counterexamples. One pool, parity, 70-cent inputs.
Times are integral offsets. Except where stated histories, declarations,
chronology and quote binding are valid. This is not the parent reader.
"""
import json
from pathlib import Path
import sys

END = 10800
SETUPS = {"none": 0, "target": 298, "both": 591}


def signs(minimum):
    # Use tenths of a microdollar. 2,575 lamports/byte at $60 per SOL.
    result = {}
    for name, size in SETUPS.items():
        paid = 7030000 + size * 1545
        assert paid <= 8200000 and 97*7000000 > 85*paid + 100*30000
        assert 7000000 >= 95*70000+60000 and 100*7000000 > 85*paid + 100*30000
        result[name] = "over" if 10*minimum > paid+30000 else "low"
    return result


def example(anchors, reviews):
    # Artificial approvals precede all example review windows. No app imports.
    assert anchors[-1][0]-anchors[0][0] < 900
    start, group, seen = anchors[0][0], None, set()
    rows, credit = [], None
    for at, units in anchors:
        if group is None or at-group > 120:
            group = at
            kind = "first" if at == start else "later"
        else:
            kind = "short"
        visit = next((q for q in reviews if 900 <= q[0]-at <= 1800), None)
        if visit is None:
            rows.append((kind, "absent"))
            continue
        decision, sale, quantity, minimum = visit
        reused = decision in seen
        seen.add(decision)  # Include visits that did not match the earlier lot.
        if quantity is None:
            state = "unquoted"
        elif units != quantity:
            state = "unit_mismatch"
        elif not 900 <= sale-at <= 1800:
            state = "outside"
        else:
            state = "shared_exact" if reused else "exact"
            if rows and rows[0][1] != "exact" and not reused and credit is None:
                credit = dict(kind=kind, signs=signs(minimum),
                              interior=start >= 120 and at+1800 < END)
        rows.append((kind, state))
    return dict(rows=rows, new=credit)


def main():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    a = [(300,100),(360,101)]
    b = [(300,100),(420,100),(421,100)]
    shared = example(a, [(1300,1298,101,800000)])
    assert shared["new"] is None and shared["rows"] == [
        ("first","unit_mismatch"),("short","shared_exact")]
    short = example(b, [(1200,None,None,None),(1330,1325,100,752041),(1450,1449,100,800000)])
    assert short["new"] == dict(kind="short",interior=True,
        signs=dict(none="over",target="low",both="low"))
    assert short["rows"][-1] == ("later","shared_exact")
    later = example(b, [(1200,None,None,None),(1320,1319,100,800000),(1325,1323,100,797310)])
    assert later["rows"][1] == ("short","outside")
    assert later["new"] == dict(kind="later",interior=True,
        signs=dict(none="over",target="over",both="over"))
    covered = example(a, [(1210,1209,100,706000),(1270,1269,101,800000)])
    assert covered["new"] is None and all(v=="low" for v in signs(706000).values())
    edge = example([(END-130,100),(END-10,100)],
                   [(END+770,None,None,None),(END+910,END+909,100,800000)])
    assert edge["new"]["kind"] == "short" and not edge["new"]["interior"]
    # The following block's first approval can share this very same endpoint.
    assert 900 <= (END+910)-END <= 1800 and 900 <= (END+909)-END <= 1800
    cases = dict(shared=shared,short=short,later=later,covered=covered,edge=edge)
    raw = (json.dumps(dict(invented=True,cases=cases),sort_keys=True,indent=2)+"\n").encode()
    file = Path(__file__).resolve().with_name("Examples.json")
    if sys.argv[1:] == ["--save"]:
        with file.open("xb") as stream:
            stream.write(raw)
    assert file.read_bytes() == raw
    print("Five invented examples verified")


if __name__ == "__main__":
    main()
