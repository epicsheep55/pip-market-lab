"""Pure synthetic row and clock mutations. No collection, pricing or scoring."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
READER = HERE.parents[1] / "field/collector.py"
SPEC = HERE.parents[2] / "evidence50/field/Input.md"
MARKER = "synthetic_private_marker"
BASE = 1_800_000_000_000_000


def need(condition, name):
    if not condition:
        raise AssertionError(name)


def fixture():
    need(sha256(READER.read_bytes()).hexdigest() ==
         "205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e", "collector drift")
    need(sha256(SPEC.read_bytes()).hexdigest() ==
         "df043901da583a5d554d22694fd082801c707935f41c1fa702aa0e99583e32c2", "schema drift")
    Pair = run_path(str(READER))["Pair"]
    cycles, details, requests = [], [], []
    for i in range(1, 13):
        offset = (i-1)*90_000_000

        def clock(us):
            return BASE + offset + us, (offset + us + 60_000_000)*1000

        def push(slot, kind, tick):
            us, ns = clock(tick)
            requests.append(dict(position=i, slot=slot, kind=kind, us=us, ns=ns))
            return us, ns

        cycle = dict(position=i, screen_us=clock(0)[0], review_us=clock(11_000_000)[0], rows=[])
        cycles.append(cycle)
        if i > 2:
            continue
        method, bps = ("order", 74) if i == 1 else ("build", 75)
        previous = push(0, "price", 50_000)
        for slot in (1, 2):
            entry = 2_200_000 + (slot-1)*4_300_000
            begin = clock(entry-100_000)
            finish = clock(entry+2_300_000)
            nominal = 1_000_000 if slot == 1 else 1_002_000
            lot = nominal - nominal*bps//10000
            sale = lot//2
            back = sale - sale*bps//10000
            p = Pair(method, 500000, *begin, previous=previous)
            p.start("entry", method, bps, 500000, *push(slot, "entry", entry))
            p.receive("entry", 500000, nominal, lot, *clock(entry+100_000))
            p.start("sale", method, bps, lot, *push(slot, "sale", entry+2_100_000))
            p.receive("sale", lot, sale, back, *clock(entry+2_200_000))
            attempt = p.finish(*finish, True, True)
            previous = p.last_dispatch
            cycle["rows"].append(dict(slot=slot, coin=10*i+slot, pool=100*i+slot,
                                      selected=True, preflight=True, started=False,
                                      amount=500000, attempt=attempt))
            details.append(dict(position=i, slot=slot, measures=p.measures(), dispatches=2,
                                entry_bps=bps, sale_bps=bps,
                                begin_ns=begin[1], finish_ns=finish[1],
                                review_ns=clock(11_000_000)[1]))
    return cycles, details, requests


def at(data, index):
    cycles, details, requests = data
    cycle = cycles[index//2]
    row = cycle["rows"][index % 2]
    detail = details[index]
    start = 1 + (index//2)*5 + (index%2)*2
    return (cycle, row, row["attempt"], detail, detail["measures"]["entry"],
            detail["measures"]["sale"], requests[start], requests[start+1])


def signature(data):
    return sorted((c["position"], r["amount"], r["attempt"]["method"],
                   r["attempt"]["minimum"]) for c in data[0] for r in c["rows"])

def shifted(data, offset):
    x = deepcopy(data)
    for cycle in x[0]:
        for k in ("screen_us", "review_us"):
            cycle[k] += offset
        for row in cycle["rows"]:
            for k in ("begin_us", "buy_us", "sale_us", "finish_us"):
                row["attempt"][k] += offset
    for detail in x[1]:
        for leg in detail["measures"].values():
            for k in ("dispatch_us", "receipt_us"):
                leg[k] += offset
    for req in x[2]:
        req["us"] += offset
    return x


def prior_counterexamples(data):
    # With a confirmed first leg only, a later sale preflight refusal is possible.
    # A claimed split at that stage cannot have come from that sale.
    x = deepcopy(data)
    x[0][0]["rows"][0]["attempt"] = dict(method="order", bps=74, amount=500000,
        event="sale_refused", reason="entry_split_refused")
    x[1][0] = dict(position=1, slot=1, dispatches=1, measures=None)
    del x[2][2]
    matched = deepcopy(x)
    matched[0][0]["rows"][0]["attempt"]["reason"] = "unknown"
    yield "sale refusal using an entry split", x, matched

    x = deepcopy(data)
    x[0][0]["rows"][0].update(amount=1, attempt=None)
    x[1][0] = dict(position=1, slot=1, dispatches=0, measures=None)
    del x[2][1:3]
    matched = deepcopy(x)
    matched[0][0]["rows"][0]["amount"] = 500000
    yield "missing assigned outcome hides invalid size", x, matched

    max_shift = 2**63-1-data[0][-1]["review_us"]
    yield "wall timestamps outside collector range", shifted(data, 2**63), shifted(data, max_shift)

    # An unknown begin tick still has to be nonnegative.
    x = deepcopy(data)
    for detail in x[1]:
        for k in ("begin_ns", "finish_ns", "review_ns"):
            detail[k] -= 60_000_000_000
        for leg in detail["measures"].values():
            for k in ("dispatch_ns", "receipt_ns"):
                leg[k] -= 60_000_000_000
    for req in x[2]:
        req["ns"] -= 60_000_000_000
    del x[1][0]["begin_ns"]
    matched = deepcopy(x)
    x[0][0]["rows"][0]["attempt"]["batch_us"] = 10_000_000
    yield "missing start forces negative tick", x, matched

    x = deepcopy(data)
    x[1][0]["review_ns"] += 1
    yield "cycle has two distinct review ticks", x, data


def independent(audit):
    data = fixture()
    path = HERE / "First.txt"
    need(sha256(path.read_bytes()).hexdigest() ==
         "35550d826d60a6db6607076ed14780e1081e1846294e7bb1153003df9980ac1e", "frozen failure drift")
    legacy = run_path(str(path))["check"]
    regressions = 0
    for reason, x, matched in prior_counterexamples(data):
        need(legacy(*x)["ok"], "negative control no longer reproduces")
        need(audit(*matched)["ok"], "valid paired control refused for " + reason)
        current = audit(*x)
        need(not current["ok"] and not current["complete"] and current["errors"], reason)
        regressions += 1

    # Distinct upstream identities, no distinct information in the dispatch
    # or quantity ledgers. The audit has no independent identity witness.
    original = audit(*data)
    swaps = 0
    for pos in (0, 1):
        changed = deepcopy(data)
        a, b = changed[0][pos]["rows"]
        for key in ("coin", "pool"):
            a[key], b[key] = b[key], a[key]
        need(changed[0] != data[0] and changed[1:] == data[1:] and signature(changed) == signature(data),
             "origin witness changed the numerical evidence")
        need(audit(*changed) == original, "origin witness unexpected additional binding")
        swaps += 1
    return dict(legacy_errors_rejected=regressions, matched_controls=regressions,
                indistinguishable_identity_swaps=swaps)


def check(audit):
    data = fixture()
    counts = dict(row_substitutions=0, amount_errors=0, malformed=0,
                  utc_errors=0, monotonic_errors=0, accepted_adjacent_nominal=0)

    def read(x):
        result = audit(*x)
        need(type(result) is dict and MARKER not in json.dumps(result, allow_nan=False), "raw leak")
        return result

    def reject(x, group, name):
        report = read(x)
        need(report["ok"] is False and report["errors"] and not report["complete"], name)
        counts[group] += 1

    baseline = read(data)
    need(baseline["ok"] and not baseline["errors"], "valid pairs refused")
    for first in (0, 2):
        # Swaps retain the full denominator and even the multiset of gross returns.
        for what in ("attempt", "measures", "detail", "requests"):
            altered = deepcopy(data)
            x, y = at(altered, first), at(altered, first+1)
            if what == "attempt":
                x[1]["attempt"], y[1]["attempt"] = y[2], x[2]
            elif what == "measures":
                x[3]["measures"], y[3]["measures"] = y[3]["measures"], x[3]["measures"]
            elif what == "detail":
                d = altered[1]
                d[first], d[first+1] = d[first+1], d[first]
            else:
                x[6]["slot"], y[6]["slot"] = 2, 1
                x[7]["slot"], y[7]["slot"] = 2, 1
            need(signature(data) == signature(altered), "denominator changed")
            reject(altered, "row_substitutions", what)
        for n in (first, first+1):
            for member, key, changed in ((4, "nominal", 2**64), (4, "minimum", 0),
                                         (5, "nominal", True), (5, "amount", None),
                                         (3, "slot", True), (3, "dispatches", 1),
                                         (6, "kind", MARKER), (2, "exact_lot", False)):
                altered = deepcopy(data)
                at(altered, n)[member][key] = changed
                reject(altered, "malformed", key)
            for member, key in ((4, "amount"), (5, "amount"), (2, "minimum"),
                                (4, "nominal"), (5, "nominal")):
                altered = deepcopy(data)
                at(altered, n)[member][key] += 2
                reject(altered, "amount_errors", key)
            altered = deepcopy(data)
            _, _, _, _, buy, sale, _, _ = at(altered, n)
            sale["amount"] = buy["nominal"]
            reject(altered, "amount_errors", "sold nominal instead of retained lot")
            for member, key in ((4, "minimum"), (5, "minimum")):
                altered = deepcopy(data)
                _, _, attempt, _, buy, sale, _, _ = at(altered, n)
                if member == 4:
                    buy[key] -= 2
                    sale["amount"] = buy[key]
                else:
                    sale[key] -= 2
                    attempt[key] = sale[key]
                reject(altered, "amount_errors", "coherent two-atom drift")
            for unit, group in (("us", "utc_errors"), ("ns", "monotonic_errors")):
                for case in ("receipt", "request", "dispatch", "spacing"):
                    altered = deepcopy(data)
                    _, _, attempt, _, buy, sale, start, stop = at(altered, n)
                    if case == "receipt":
                        buy["receipt_"+unit] = buy["dispatch_"+unit]-1
                    elif case == "request":
                        start[unit] += 1
                    elif case == "dispatch":
                        sale["dispatch_"+unit] += 1
                    else:
                        stop[unit] -= 1
                        sale["dispatch_"+unit] -= 1
                        if unit == "us":
                            attempt["sale_us"] -= 1
                    reject(altered, group, case)
        # The exact integer endpoint cannot move down even by a whole unit.
        changed = deepcopy(data)
        buy, sale = at(changed, first)[4:6]
        buy["minimum"] -= 1
        sale["amount"] = buy["minimum"]
        reject(changed, "amount_errors", "one atom beyond integer threshold")
        # Original pre-slippage values are not reconstructible from retained minima.
        twin = deepcopy(data)
        buy = at(twin, first)[4]
        buy["nominal"] -= 1
        need(buy["nominal"] - buy["nominal"]*twin[1][first]["entry_bps"]//10000 ==
             buy["minimum"], "rounding witness")
        need(twin[0] == data[0] and read(twin)["ok"], "valid adjacent nominal rejected")
        counts["accepted_adjacent_nominal"] += 1

    # Expose both ends of the price convention. A fractional Order threshold
    # can legally differ by less than one atom. Build requires the ceiling.
    for first in (0, 2):
        changed = deepcopy(data)
        _, _, a, d, _, sale, _, _ = at(changed, first)
        need(sale["nominal"]*d["sale_bps"] % 10000 != 0, "fractional endpoint needed")
        sale["minimum"] -= 1
        a["minimum"] = sale["minimum"]
        if first == 0:
            need(read(changed)["ok"], "valid Order floor rejected")
        else:
            reject(changed, "amount_errors", "Build floor accepted")
    counts["fractional_conventions"] = 2

    for source in (1, 2):
        for mode in ("missing", "extra", "duplicate"):
            altered = deepcopy(data)
            items = altered[source]
            if mode == "missing":
                del items[1]
            elif mode == "extra":
                items.append(deepcopy(items[1]))
            else:
                items[2] = deepcopy(items[1])
            reject(altered, "row_substitutions", mode)
    partial = deepcopy(data)
    for name in ("begin_ns", "finish_ns", "review_ns"):
        del partial[1][0][name]
    report = read(partial)
    need(report["ok"] and not report["complete"] and report["unknown"], "missing clocks inferred")
    counts["missing_clocks_unknown"] = 1

    # Exact 12s pair and 19.999999s queue. Shift the second call and keep
    # the first row's timestamps untouched. Both rows share one review.
    edge = deepcopy(data)
    cycle, _, a, d, buy, sale, start, stop = at(edge, 3)
    for leg, req in ((buy, start), (sale, stop)):
        for unit, step in (("us", 10_000_000), ("ns", 10_000_000_000)):
            leg["dispatch_"+unit] += step
            leg["receipt_"+unit] += step
            req[unit] += step
    a.update(buy_us=start["us"], sale_us=stop["us"], finish_us=start["us"]+12_000_000,
             begin_us=start["us"]-7_999_999, batch_us=19_999_999, pair_us=12_000_000)
    d.update(begin_ns=start["ns"]-7_999_999_000, finish_ns=start["ns"]+12_000_000_000)
    cycle["review_us"] = a["finish_us"] + 100_000
    edge[1][2]["review_ns"] = d["review_ns"] = d["finish_ns"] + 100_000_000
    need(read(edge)["ok"], "valid timing edge rejected")
    for group, key, delta in (("monotonic_errors", "finish_ns", 1),
                              ("monotonic_errors", "begin_ns", -1000),
                              ("utc_errors", "finish_us", 1), ("utc_errors", "begin_us", -1)):
        altered = deepcopy(edge)
        clock = at(altered, 3)[3 if key.endswith("ns") else 2]
        clock[key] += delta
        if key == "begin_ns":
            at(altered, 3)[2]["batch_us"] = 20_000_000
        reject(altered, group, key)
    # Keep both per-row reviews identical and test each age calculation alone.
    boundary = deepcopy(data)
    cycle, _, _, _, buy, *_ = at(boundary, 0)
    cycle["review_us"] = buy["dispatch_us"] + 60_000_000
    for detail in boundary[1][:2]:
        detail["review_ns"] = buy["dispatch_ns"] + 60_000_000_000
    need(read(boundary)["ok"], "exact review deadline rejected")
    for unit in ("us", "ns"):
        stale = deepcopy(boundary)
        if unit == "us":
            stale[0][0]["review_us"] += 1
            reject(stale, "utc_errors", "late wall review")
        else:
            for detail in stale[1][:2]:
                detail["review_ns"] += 1
            reject(stale, "monotonic_errors", "late monotonic review")
    return dict(counts, **independent(audit))


if __name__ == "__main__":
    print(json.dumps(check(run_path(str(HERE.parent / "audit.py"))["check"]), sort_keys=True))

