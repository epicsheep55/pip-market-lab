"""Check PIP-91 aggregate arithmetic against pins. Reads named aggregates only, never events."""
import argparse
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

PIN = "2423ac4d69a7406e7dd991db7afeb9d8fec83e03ee1fe346a446b4d9f3c849ef"
LOT = "879aa4bf47a07a83f8f741f82cf8515c5196b0ab00835b888089457368ee2b79"
START = 1798421400
GROUPS = ("approved", "risk", "quoted")
DELAYS = ("quarter", "late")
HIST = ("original", "missing", "first", "visits", "availability")
CAUSES = set(("skipped_safety skipped_sale skipped_account skipped_chart deferred_votes "
              "quote_unavailable other_quote_issue unknown verified_full").split())
BASE = {"anchor_quote", "anchor_tie", "anchor_history", "anchor_scale"}
FOLLOW = set("later_tie cycle later_history later_quote unordered later_scale larger smaller sale_time exact".split())
ORIGINAL = (set(("absent anchor_history anchor_tie anchor_quote later_tie cycle later_history "
                 "later_quote unordered scale_mismatch larger same_outside smaller_outside").split())
            | {f"{size}_{rate}_{state}" for size in ("same", "smaller")
               for rate in ("assumed", "bound") for state in ("covers", "unproven")})
LABELS = dict(original=ORIGINAL, missing=CAUSES, first=BASE | FOLLOW | {"absent"},
              visits=BASE | FOLLOW, availability={"first", "later_only", "none"})


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(x):
    return isinstance(x, str) and re.fullmatch("[a-f0-9]{64}", x) is not None


def natural(x):
    return type(x) is int and x >= 0


def keys(obj, expected):
    need(type(obj) is dict and set(obj) == set(expected), "unexpected object shape")


def unique(pairs):
    result = dict(pairs)
    need(len(result) == len(pairs), "duplicate JSON key")
    return result


def reject_number(_):
    raise ValueError("non-integer JSON number")


def read(path, expected):
    path = Path(path)
    need(digest(expected), "bad file digest")
    need(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 2_000_000,
         "invalid aggregate file")
    data = path.read_bytes()
    need(sha256(data).hexdigest() == expected, "file hash mismatch")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                      parse_float=reject_number, parse_constant=reject_number)


def transitions(old):
    """Possible PIP-91 first grades given a PIP-62 outcome, allowing absent to preempt a bad start."""
    if old == "absent":
        return {"absent"}
    if old in {"anchor_history", "anchor_tie"}:
        return {"absent", old}
    if old == "anchor_quote":
        return {"absent", "anchor_quote", "anchor_tie"}
    common = {"anchor_quote", "anchor_scale"}
    if old in {"later_tie", "later_history", "cycle", "later_quote"}:
        return common | {old}
    common.add("later_quote")
    if old == "unordered":
        return common | {"unordered"}
    if "_assumed_" in old:
        return common
    common.add("later_scale")
    if old == "scale_mismatch":
        return common
    if old.startswith("same_"):
        return common | {"sale_time", "exact"}
    return common | {"larger" if old == "larger" else "smaller"}


def compatible(o, f, later, rescue):
    """Integral bipartite matching checks if old and new first counts could refer to the same starts."""
    old, first = o.copy(), f.copy()
    failed = sum(first[x] for x in FOLLOW - {"exact"})
    need(rescue <= min(old["later_quote"], first["later_quote"], later)
         and later <= failed, "impossible later-only or rescue count")
    # A rescued start had a usable anchor and no first lot. Reserve that exact transition.
    old["later_quote"] -= rescue
    first["later_quote"] -= rescue
    graph = defaultdict(Counter)

    def edge(x, y, v):
        graph[x][y] = v
        graph[y][x] = 0

    for source, count in old.items():
        edge("s", "o_" + source, count)
        for target in transitions(source):
            cap = count
            if source == target == "later_quote":
                # Extra missing-with-usable-anchor starts cannot consume a later-only slot.
                cap = min(cap, failed - later)
            edge("o_" + source, "f_" + target, cap)
    for target, count in first.items():
        edge("f_" + target, "t", count)
    while sum(graph["s"].values()):
        parent = {"s": None}
        queue = deque(["s"])
        while queue and "t" not in parent:
            x = queue.popleft()
            for y, cap in graph[x].items():
                if cap > 0 and y not in parent:
                    parent[y] = x
                    queue.append(y)
        need("t" in parent, "incompatible original, first or rescue counts")
        path = []
        y = "t"
        while y != "s":
            path.append((parent[y], y))
            y = parent[y]
        flow = min(graph[x][y] for x, y in path)
        for x, y in path:
            graph[x][y] -= flow
            graph[y][x] += flow


def section(obj):
    keys(obj, (*HIST, "n", "rescued"))
    n = obj["n"]
    need(natural(n) and natural(obj["rescued"]), "invalid count")
    for label, allowed in LABELS.items():
        counts = obj[label]
        need(type(counts) is dict and set(counts) <= allowed and
             all(natural(x) and x > 0 for x in counts.values()), "invalid sparse histogram")
    old, miss, first, visits, avail = (Counter(obj[name]) for name in HIST)
    need(sum(old.values()) == sum(first.values()) == sum(avail.values()) == n, "wrong denominator")
    need(old["later_quote"] == sum(miss.values()), "reason denominator")
    need(all(first[k] <= visits[k] for k in BASE | FOLLOW), "missing first visits")
    need(all(not visits[k] or first[k] > 0 for k in BASE), "anchor status drift")
    need(not any(visits[k] for k in FOLLOW) or any(first[k] for k in FOLLOW), "visits without usable anchor")
    need(visits["later_tie"] != 1 and visits["later_tie"] >= 2 * first["later_tie"], "incomplete tied block")
    need(first["exact"] == avail["first"] and visits["exact"] >= avail["first"] + avail["later_only"]
         and (not visits["exact"] or avail["first"] + avail["later_only"] > 0), "exact coverage")
    need(not old["unordered"] and not visits["unordered"], "impossible buy time after PIP-62 freshness checks")
    compatible(old, first, avail["later_only"], obj["rescued"])


def groups(data):
    keys(data, GROUPS)
    for group, result in data.items():
        keys(result, DELAYS)
        for slot in result.values():
            section(slot)
        q, late = (result[t] for t in DELAYS)
        need(q["n"] == late["n"], "group starts changed")
        for label in ("anchor_history", "anchor_quote", "anchor_tie"):
            need(q["original"].get(label, 0) == late["original"].get(label, 0), "original anchor drift")
        if group == "quoted":
            need("anchor_quote" not in q["original"], "parent quoted group requires a lot")


def reconcile(data, parent, i):
    keys(parent, ("pin", "index", "start", "end", "outcome"))
    start = START + i * 7200
    need(parent["pin"] == LOT and natural(parent["index"]) and parent["index"] == i and
         (parent["start"], parent["end"]) == (start, start + 7200), "wrong parent period or design")
    info = parent["outcome"]
    keys(info["groups"], GROUPS)
    scan = info["scan"]
    for metric in ("rows", "first_hour", "pools"):
        need(natural(scan[metric]), "bad scan count")
    usable = scan["grades"].get("usable", 0)
    need(natural(usable) and usable <= scan["rows"], "bad usable count")
    for group, both in data.items():
        p = info["groups"][group]
        n = both["quarter"]["n"]
        need(natural(p["anchors"]) and n == p["anchors"] <= min(scan["first_hour"], scan["pools"]),
             "parent start count")
        # Within a group each pool has a single start, and the follow-up windows are disjoint.
        need(n + sum(sum(x["visits"].values()) for x in both.values()) <= scan["rows"],
             "more distinct visits than retained rows")
        missing = p["profiles"].get("missing", 0)
        need(natural(missing) and missing <= n and natural(p["history"]) and
             n - p["history"] == both["quarter"]["original"].get("anchor_history", 0)
             and both["quarter"]["original"].get("anchor_quote", 0) <= missing,
             "denominator disagrees with original profile")
        always_bound = ("exact", "sale_time", "larger", "smaller", "later_scale")
        need(n - missing + sum(x["visits"].get(code, 0) for x in both.values() for code in always_bound)
             <= usable, "too many lots for original scan")
        keys(p["checks"], DELAYS)
        for slot, q in both.items():
            ref = p["checks"][slot]
            need(natural(ref["attempts"]) and n == ref["attempts"] and
                 type(ref["counts"]) is dict and all(natural(v) for v in ref["counts"].values())
                 and q["original"] == ref["counts"], "parent comparison mismatch")


def period(path, expected, source, pin=PIN, parent_file=None):
    need(digest(source), "parent digest required")
    return _child(path, expected, source, pin, parent_file)


def _child(path, expected, source, pin, parent_file):
    path = Path(path)
    match = re.fullmatch(r"Gap-([0-9])\.json", path.name)
    need(match and pin == PIN, "period filename or pin")
    i = int(match[1])
    data = read(path, expected)
    keys(data, ("pin", "index", "source", "groups"))
    need(data["pin"] == pin and natural(data["index"]) and data["index"] == i and
         digest(data["source"]) and (source is None or data["source"] == source), "period linkage")
    groups(data["groups"])
    if parent_file is not None:
        need(Path(parent_file).name == f"Pair-{i}.json", "wrong parent filename")
        reconcile(data["groups"], read(parent_file, data["source"]), i)
    return data


def combine(items):
    if not items:
        return None
    answer = {g: {} for g in GROUPS}
    for g in GROUPS:
        for t in DELAYS:
            parts = [item[g][t] for item in items]
            merged = {k: sum(p[k] for p in parts) for k in ("n", "rescued")}
            for k in HIST:
                bins = Counter()
                for p in parts:
                    bins.update(p[k])
                merged[k] = dict(bins)
            answer[g][t] = merged
    groups(answer)
    return answer


def total(path, expected, pin=PIN, parent_dir=None, inputs=None):
    path = Path(path)
    match = re.fullmatch(r"Total-(5|10)\.json", path.name)
    need(match and pin == PIN, "total filename or pin")
    n = int(match[1])
    data = read(path, expected)
    keys(data, ("pin", "n", "inputs", "missing", "early", "fresh"))
    links = data["inputs"]
    need(data["pin"] == pin and data["n"] == n and type(links) is list and len(links) == n
         and all(x == "missing" or digest(x) for x in links), "bad total header")
    need(inputs is None or inputs == links, "external input list mismatch")
    skipped = [i for i, d in enumerate(links) if d == "missing"]
    need(type(data["missing"]) is list and all(natural(x) for x in data["missing"])
         and data["missing"] == skipped, "wrong missing periods")
    blocks = {"early": [], "fresh": []}
    for i, h in enumerate(links):
        sibling = path.with_name(f"Gap-{i}.json")
        if i in skipped:
            need(not sibling.exists(), "omitted period file exists")
            continue
        parent = None if parent_dir is None else Path(parent_dir) / f"Pair-{i}.json"
        child = _child(sibling, h, None, pin, parent)
        blocks["early" if i < 2 else "fresh"].append(child["groups"])
    for label, parts in blocks.items():
        if data[label] is not None:
            groups(data[label])
        need(combine(parts) == data[label], "incorrect " + label + " subtotal")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_filename", type=Path)
    parser.add_argument("expected_file_digest")
    parser.add_argument("parent_sha", nargs="?")
    parser.add_argument("--pin", default=PIN)
    parser.add_argument("--parent-file", type=Path)
    parser.add_argument("--parent-dir", type=Path)
    parser.add_argument("--inputs", nargs="+")
    a = parser.parse_args()
    path = a.input_filename
    result = dict(verified=path.name, digest=a.expected_file_digest, pin=a.pin)
    if path.name.startswith("Total-"):
        need(a.parent_sha is None and not a.parent_file, "use --parent-dir for totals")
        doc = total(path, a.expected_file_digest, a.pin, a.parent_dir, a.inputs)
        result.update(parent_files=a.parent_dir is not None, external_inputs=a.inputs is not None,
                      missing=doc["missing"], split="0-1 / 2+")
    else:
        need(not a.parent_dir and not a.inputs and a.parent_sha, "period requires parent digest")
        doc = period(path, a.expected_file_digest, a.parent_sha, a.pin, a.parent_file)
        result.update(parent_file=a.parent_file is not None, source=a.parent_sha, index=doc["index"])
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, IndexError, TypeError, OSError, RecursionError) as err:
        print("Aggregate verification failed", str(err) if type(err) is ValueError else type(err).__name__,
              file=sys.stderr)
        sys.exit(1)
