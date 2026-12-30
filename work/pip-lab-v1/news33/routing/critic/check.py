"""Deterministic, offline mapping challenge. No published event is asserted."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
ROWS = HERE.parents[2] / "world33" / "operator" / "Listings.json"
DIGEST = "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
FIELDS = ("country", "venue", "symbol", "instrument_id")
US = ("US", "XNAS", "AMD", "sec:cik:0000002488")
IL = ("IL", "XTAE", "AMD", "BBG0128Y7J20")
GOOG = ("US", "XNAS", "GOOG", "sec:cik:0001652044")
GOOGL = ("US", "XNAS", "GOOGL", "sec:cik:0001652044")
OLD = ("IL", "XTAE", "RADA", "BBG00Z2WSFL2")


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def inventory():
    raw = ROWS.read_bytes()
    need(sha256(raw).hexdigest() == DIGEST, "unexpected input snapshot")
    obj = json.loads(raw)
    need(obj["mode"] == "observed", "sample changed")
    return obj["rows"]


def coordinates(row):
    field = "issuer_id" if row["country"] == "US" else "figi"
    return row["country"], row["venue"], row["symbol"], row.get(field)


def observed(rows):
    us = [r for r in rows if r["country"] == "US"]
    il = [r for r in rows if r["country"] == "IL"]
    overlap = {r["symbol"] for r in us} & {r["symbol"] for r in il}
    with_id = {r["symbol"] for r in us if r["issuer_id"]} & overlap
    ids = Counter(r["issuer_id"] for r in us if r["issuer_id"] is not None)
    repeated = [n for n in ids.values() if n > 1]
    result = dict(inventory=len(rows), US=len(us), IL=len(il), shared_symbols=len(overlap),
                  shared_with_us_cik=len(with_id), multiple_row_ciks=len(repeated),
                  rows_with_shared_cik=sum(repeated), missing_us_cik=sum(not r["issuer_id"] for r in us))
    need(tuple(result.values()) == (11624, 8852, 537, 93, 88, 815, 2337, 1448), "inventory counts")
    selected = {coordinates(r): r for r in us + il if coordinates(r) in (US, IL, GOOG, GOOGL, OLD)}
    need(len(selected) == 5, "named controls")
    return result, selected


def target(key):
    return dict(zip(FIELDS, key, strict=True))


def event(*keys, category="filing"):
    # Synthetic envelope for the listing API only. No new document or claim.
    return dict(id="mapping-control", issuer="Synthetic test", category=category,
                listings=[target(key) for key in keys])


def invoke(resolve, doc, rows, expected, label):
    before = deepcopy(doc), deepcopy(rows)
    try:
        answer = resolve(doc, rows)
    except ValueError:
        need(expected is None, label + " rejected")
    else:
        need(expected is not None, label + " accepted")
        need(type(answer) is list and all(type(x) is tuple and len(x) == 4 for x in answer)
             and answer == sorted(expected), label + " incorrect mapping")
    finally:
        need((doc, rows) == before, label + " mutated inputs")


def known_cases(resolve, rows, selected):
    # Every event is a synthetic probe. The listing rows are unchanged.
    for key in (US, IL, GOOG, GOOGL):
        invoke(resolve, event(key), rows, [key], key[2] + " scoped")
    invoke(resolve, event(OLD), rows, None, "known inactive")
    invoke(resolve, event(category="macro"), rows, [], "context")
    small = list(selected.values())
    for keys in permutations((US, IL, GOOGL)):
        for source in (small, small[::-1]):
            invoke(resolve, event(*keys), source, keys, "deterministic order")
    for keys in ((GOOG, GOOGL), (GOOGL, GOOG)):
        invoke(resolve, event(*keys), small, keys, "explicit classes")
    return dict(whole_inventory_probes=6, mixed_orders=12, explicit_classes=2)


def enumeration(resolve, rows):
    # Exercise individual mapping coordinates in bulk, never as a claim about a real document.
    supplied = [coordinates(r) for r in rows if
                (r["country"] == "US" and r["issuer_id"] is not None)
                or (r["country"] == "IL" and r["figi"] != OLD[3])]
    need(len(set(supplied)) == len(supplied) == 7940, "structurally addressable keys")
    for requested, inventory_rows in ((supplied, rows[::-1]), (supplied[::-1], rows)):
        invoke(resolve, event(*requested), inventory_rows, supplied, "snapshot enumeration")
    absent = [r for r in rows if r["country"] == "US" and r["issuer_id"] is None]
    for r in absent:
        false_id = coordinates(r)[:3] + (US[3],)
        invoke(resolve, event(false_id), [r], None, "CIK guessed")
    return dict(keys_in_bulk_probe=len(supplied), invented_cik_rejected=len(absent))


def malformed(resolve, selected):
    small = list(selected.values())
    rejected = 0
    for identity in (US, IL):
        for field in FIELDS:
            item = target(identity)
            wrong = [None, False, 1, [], {}, "", item[field].lower(),
                     item[field] + " ", " " + item[field], item[field] + "\n"]
            if field == "instrument_id":
                wrong.extend([IL[-1] if identity == US else US[-1]])
                if identity == IL:
                    wrong.extend(selected[IL][k] for k in ("composite_figi", "shareclass_figi"))
            for replacement in wrong:
                if replacement == item[field]:
                    continue
                doc = event(identity)
                doc["listings"][0][field] = replacement
                invoke(resolve, doc, small, None, "mutated " + field)
                rejected += 1
            doc = event(identity)
            del doc["listings"][0][field]
            invoke(resolve, doc, small, None, "missing " + field)
            rejected += 1
    for value in (None, False, "AMD", {}, [None], [True], ["AMD"], [target(US), None],
                  [target(US) | {"active": True}], [target(US), target(US)]):
        invoke(resolve, event() | {"listings": value}, small, None, "bad collection")
        rejected += 1
    for invalid in (event(), event(US, OLD), event(US, US), event(US, IL, US),
                    event(US, category="macro"), event(US, category="unknown"),
                    None, [], {}, {"category": "macro"}, {"listings": []}):
        invoke(resolve, invalid, small, None, "empty, duplicate or partially stale")
        rejected += 1
    return rejected


def reassign(resolve, selected):
    a, b, stale = (selected[k] for k in (US, IL, OLD))
    cases = 0
    for key, row, changed in ((US, a, a | {"issuer_id": GOOG[-1]}),
                              (IL, b, b | {"figi": "BBG000BBBCF7"})):
        for repeated in (row.copy(), changed):
            for ls in ([row, repeated], [repeated, row]):
                invoke(resolve, event(key), ls, None, "repeated local key")
                cases += 1
        invoke(resolve, event(key), [changed], None, "identifier replaced")
        cases += 1
    for muted in (stale | {"timing": b["timing"]}, stale | {"timing": None},
                  stale | {"timing": b["timing"], "symbol": "FRESH", "name": b["name"]}):
        invoke(resolve, event(coordinates(muted)), [muted], None, "warning masked")
        cases += 1
    invoke(resolve, event(IL), [b | {"timing": stale["timing"]}], None, "warning carried")
    return cases + 1


def archived_failure(resolve, selected):
    first = HERE.parent / "first" / "identity.py"
    need(sha256(first.read_bytes()).hexdigest() ==
         "9c70136a73ec65a454476b5e4bfa37f408607417dbcee680b22a6c20beb83d25",
         "archived evidence changed")
    old = run_path(str(first))["resolve"]
    original = selected[IL]
    extra = original | {"symbol": "SECOND"}
    identity = coordinates(extra)
    sample = [original, extra]
    invoke(old, event(IL, identity), sample, [IL, identity], "archived disproof")
    for keys in ((IL, identity), (identity, IL), (IL,), (identity,)):
        for order in (sample, sample[::-1]):
            invoke(resolve, event(*keys), order, None, "shared venue FIGI")
    for role in ("composite_figi", "shareclass_figi"):
        injected = selected[US] | {role: IL[-1]}
        invoke(resolve, event(IL), [original, injected], None, "venue FIGI crossed roles")
    return dict(archived_counterexample=1, venue_figi_rejections=10)


def warnings(resolve, selected):
    cases = 0
    for key in (US, IL):
        row = selected[key]
        for field, value in (("historical", True), ("inactive", True), ("stale", True),
                             ("freshness_conflict", True), ("identity_conflict", True),
                             ("duplicate", True), ("delisted", True), ("suspended", True),
                             ("warning", "stale"), ("warnings", ["stale"]), ("active", False),
                             ("active", 1), ("active", None), ("timing", None),
                             ("timing", "Fresh"), ("source", "other")):
            altered = row | {"active": True} | {field: value}
            invoke(resolve, event(key), [altered], None, "overridden flag " + field)
            cases += 1
    slot = selected[IL] | {"symbol": OLD[2], "active": True}
    invoke(resolve, event(coordinates(slot)), [slot], None, "warned slot reused")
    return cases + 1


def mutable(resolve, selected):
    # Reuse the exact same mutable objects. A cached positive answer cannot survive a change.
    row = selected[US].copy()
    doc, rows = event(US), [row]
    invoke(resolve, doc, rows, [US], "clean record")
    prior_result = resolve(doc, rows)
    row["issuer_id"] = GOOG[3]
    invoke(resolve, doc, rows, None, "cached stale identity")
    need(prior_result == [US], "old result aliased the nested record")
    changed = coordinates(row)
    doc["listings"][0]["instrument_id"] = GOOG[3]
    # If both sides are replaced coherently, an equality check cannot authenticate the snapshot.
    invoke(resolve, doc, rows, [changed], "input trust boundary")
    row["issuer_id"] = US[3]
    invoke(resolve, doc, rows, None, "changed identity against approved input")
    doc["listings"][0]["instrument_id"] = US[3]
    invoke(resolve, doc, rows, [US], "restored record")
    prior_result.clear()
    invoke(resolve, doc, rows, [US], "detached output")
    return dict(mutation_steps=6, consistent_joint_replacement_accepted=1)


def check():
    resolve = run_path(str(HERE.parent / "identity.py"))["resolve"]
    rows = inventory()
    counts, selected = observed(rows)
    tests = known_cases(resolve, rows, selected)
    tests.update(enumeration(resolve, rows))
    tests["malformed_rejected"] = malformed(resolve, selected)
    tests["held_reassignments_or_warnings"] = reassign(resolve, selected)
    tests["warnings_rejected"] = warnings(resolve, selected)
    tests.update(archived_failure(resolve, selected))
    tests.update(mutable(resolve, selected))
    return {"observed": counts, "synthetic": tests}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
