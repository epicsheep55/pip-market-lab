"""Independent regional FIGI controls. Observations and adversarial mutations stay separate."""
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import re
from runpy import run_path


ROOT = Path(__file__).resolve().parents[1]
INPUTS = (
    ("regions/first", "4a89a8f7d0b6c9a0cbc11793efefc0fd5f2835da6b9ea4b02da99e2cb4f3f027"),
    ("first", "7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b"),
)
ROLES = ("figi", "composite_figi", "shareclass_figi")
# Cases identified by the two evidence rows in opportunity/regions/Freshness.md.
STALE = {"BBG00Z2WSFL2", "BBG000BB9KX2"}


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def digit(stem):
    # Sum the decimal digits of each entire weighted base-36 value.
    return str(-sum(int(c) for i, x in enumerate(stem)
                    for c in str(int(x, 36) * (1 + i % 2))) % 10)


def templates():
    rows = []
    for folder, digest in INPUTS:
        raw = (ROOT.parent / "opportunity" / folder / "rows.jsonl").read_bytes()
        need(sha256(raw).hexdigest() == digest, "input changed")
        rows.extend(json.loads(line) for line in raw.splitlines())
    groups = defaultdict(list)
    levels = {k: set() for k in ROLES}
    for r in rows:
        for key in ROLES:
            code = r[key]
            need(re.fullmatch(r"BBG[0-9B-DF-HJ-NP-TV-Z]{8}[0-9]", code)
                 and digit(code[:-1]) == code[-1], "unexpected identifier")
            levels[key].add(code)
        groups[r["shareclass_figi"]].append(r)
    need(not any(levels[a] & levels[b] for a, b in permutations(ROLES, 2)), "roles overlap")
    need(len(levels["figi"]) == len(levels["composite_figi"]) == len(rows) == 1366,
         "venue inventory")
    need(STALE <= levels["figi"], "missing historical record")
    return rows, groups


def run(resolve, rows):
    original = deepcopy(rows)
    output = resolve(rows)
    need(original == rows and len(output) == len(rows), "order or mutation")
    for r, out in zip(rows, output, strict=True):
        need(not out["price_usable"] and not out["prior_usable"], "inventory became a price")
        need(not out["dual_listed"], "share-class evidence became ISIN evidence")
        need(not out["issuer_id"], "inventory assigned issuer")
        need(out["freshness_conflict"] is (type(r["figi"]) is str and r["figi"] in STALE),
             "freshness scope")
        if out["identity_conflict"] or out["freshness_conflict"]:
            need(not out["shareclass_linked"], "compromised support")
        if out["listing_id"]:
            need(out["symbol"] == r["symbol"], "row attribution")
    return output


def baseline(resolve, rows, groups):
    cross = [items for items in groups.values() if len({(x["country"], x["venue"]) for x in items}) > 1]
    supported = {x["figi"] for items in cross for x in items if x["figi"] not in STALE}
    need((len(groups), len(cross), len(supported)) == (1357, 8, 17), "cross-market control")
    for original in (rows, rows[::-1]):
        result = run(resolve, original)
        need(len({o["listing_id"] for o in result if o["listing_id"]}) == len(rows), "listing collision")
        for raw, out in zip(original, result, strict=True):
            need(out["shareclass_linked"] is (raw["figi"] in supported), "per-row support")
            need(not out["identity_conflict"], "freshness promoted to identity conflict")
    return dict(rows=len(rows), distinct_shareclasses=len(groups), cross_market_classes=len(cross),
                linked_rows=len(supported), known_freshness_conflicts=len(STALE))


def altered_ids(resolve, one, other):
    count = 0
    for field in ROLES:
        value = one[field]
        bad = [None, 12, False, [], {}, "", value[1:], value + "0", value.lower(), value + " ",
               "Ｂ" + value[1:]]
        for stem in ("BBGAAAA0000", "BBX00000000"):
            bad.append(stem + digit(stem))
        bad.extend(value[:-1] + d for d in "0123456789" if d != value[-1])
        bad.extend(one[k] for k in ROLES if k != field)
        for replacement in bad:
            out = run(resolve, [one | {field: replacement}, other])
            need(not any(o["shareclass_linked"] for o in out), "malformed identifier linked")
            need(out[0]["issues"] or out[0]["identity_conflict"], "malformed identifier hidden")
            count += 1
    return count


def collisions(resolve, a, b, x):
    # a and b share a class on different markets. x is an unrelated class in a's market.
    pairs = [
        (a, a | {"symbol": "SYNTHETIC"}),
        (a, b | {"figi": a["figi"]}),
        (a, b | {"composite_figi": a["composite_figi"]}),
        (a, x | {"composite_figi": a["composite_figi"]}),
        (a, x | {"symbol": a["symbol"]}),
        (a, a | {"shareclass_figi": x["shareclass_figi"]}),
        (a, a | {"composite_figi": x["composite_figi"]}),
    ]
    pairs.extend((a, x | {right: a[left]}) for left, right in permutations(ROLES, 2))
    for pair in pairs:
        for order in (pair, pair[::-1]):
            out = run(resolve, list(order))
            need(all(o["identity_conflict"] for o in out), "conflicted identity missed")
    control = run(resolve, [b, x | {"symbol": b["symbol"]}])
    need(all(o["symbol_collision"] for o in control)
         and not any(o["shareclass_linked"] or o["identity_conflict"] for o in control),
         "ticker alone affected identity")
    same_market = run(resolve, [a, x | {"shareclass_figi": a["shareclass_figi"]}])
    need(not any(o["shareclass_linked"] for o in same_market), "same market linked")
    repeat = run(resolve, [a, a.copy()])
    need(all(o["duplicate"] and not o["shareclass_linked"] and not o["identity_conflict"]
             for o in repeat), "exact duplicate affected identity")
    return len(pairs)


def historical(resolve, rows, groups, a, b):
    cases = 0
    for stale in (r for r in rows if r["figi"] in STALE):
        replacement = next(r for r in rows if r["venue"] == stale["venue"] and r["figi"] not in STALE)
        renamed = stale | {"symbol": "NEWLABEL", "name": "Synthetic renamed listing"}
        same_text = replacement | {"symbol": stale["symbol"], "name": stale["name"]}
        for candidate, expected in ((renamed, True), (same_text, False)):
            out = run(resolve, [candidate])[0]
            need(out["freshness_conflict"] is expected and not out["identity_conflict"],
                 "ticker-based freshness")
            cases += 1
        mixed = run(resolve, [stale, renamed])
        need(all(o["identity_conflict"] and o["freshness_conflict"] for o in mixed),
             "identity masked freshness")
        linked = stale | {"shareclass_figi": a["shareclass_figi"]}
        pair = run(resolve, [a, linked])
        need(not any(o["shareclass_linked"] for o in pair), "stale anchor")
        trio = run(resolve, [a, linked, b])
        need([o["shareclass_linked"] for o in trio] == [True, False, True], "stale harmed peers")
        cases += 3
    first, second, last = next(v for v in groups.values() if len(v) == 3)
    duplicate_market = last | {"symbol": "INVENTED"}
    for order in permutations((first, second, last, duplicate_market)):
        result = run(resolve, list(order))
        for raw, out in zip(order, result, strict=True):
            conflicted = raw["figi"] == last["figi"]
            need(out["identity_conflict"] is conflicted and out["shareclass_linked"] is not conflicted,
                 "compromised member spread")
        cases += 1
    return cases


def contamination(resolve, rows, a, b):
    tel = next(r for r in rows if r["country"] == "IL" and r["figi"] not in STALE)
    changes = ({"issuer_id": "lab:1234"}, {"isin": "USZLAB001A86"}, {"kind": "fund"},
               {"exch_code": None}, {"exch_code": "XX"}, {"exch_code": []},
               {"price": "100.00"}, {"prior": "99.00"}, {"asof": "2026-12-28"},
               {"currency": "USD"}, {"price_kind": "close"}, {"volume": 10},
               {"prior_asof": "2026-12-27"})
    cases = 0
    for original in (a, tel | {"shareclass_figi": a["shareclass_figi"]}):
        need(all(o["shareclass_linked"] for o in run(resolve, [original, b])), "invalid control")
        other_source = "openfigi_xtae" if original["source"] == "openfigi_regions" else "openfigi_regions"
        for patch in (*changes, {"source": other_source}):
            out = run(resolve, [original | patch, b])
            need(not any(o["shareclass_linked"] for o in out), "invalid inventory supported peer")
            need(out[0]["issues"] and out[0]["shareclass_id"] is None and out[0]["security_id"] is None,
                 "unexpected identity survived invalid input")
            cases += 1
    quote = a | dict(source="proofalpha", price="100", prior="99.00", price_kind="close",
                     asof="2026-12-29", prior_asof="2026-12-28", currency="GBP",
                     issuer_id="lab:1234", isin="USZLAB001A86")
    for order in permutations((a, quote, b)):
        output = resolve(list(order))
        for r, out in zip(order, output, strict=True):
            if r["source"] == "proofalpha":
                need(out["price_usable"] and out["prior_usable"] and out["issuer_id"]
                     and not out["shareclass_linked"], "independent synthetic mark discarded")
            else:
                need(not out["price_usable"] and not out["prior_usable"] and not out["issuer_id"]
                     and not out["security_id"] and out["shareclass_linked"], "cross-source transfer")
        cases += 1
    return cases


def check():
    resolve = run_path(str(ROOT / "regions" / "identity.py"))["resolve"]
    rows, groups = templates()
    observed = baseline(resolve, rows, groups)
    a, b = next(v for v in groups.values() if len(v) == 2)
    x = next(r for r in rows if r["venue"] == a["venue"] and r["figi"] != a["figi"])
    synthetic = dict(malformed_or_repeated_fields=altered_ids(resolve, a, b),
                     identity_collisions=collisions(resolve, a, b, x),
                     freshness_or_peer_cases=historical(resolve, rows, groups, a, b),
                     source_isolation_cases=contamination(resolve, rows, a, b))
    return {"observed_inventory": observed, "synthetic_controls": synthetic}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
