"""Join the six sealed study outputs without importing or executing release.py."""
from __future__ import annotations

import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "operator/study"
SEALS = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
RELEASE = "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"
ASSET_KEYS = {"quote_mint", "quoteMint", "quote_asset", "quote_currency", "is_direct",
              "market_pair", "direct_usdc", "pool_quote", "hop_count", "routePlan"}
FLAGS = ("mint", "migration", "macro", "safety", "recent_sale", "rate", "report",
         "tape_checked", "usd_mark")


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def sealed(path, expected):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == expected, path.name)
    return raw


def pairs(items):
    out = dict(items)
    need(len(items) == len(out), "Duplicate field")
    return out


def fields(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from fields(child)
    elif isinstance(value, list):
        for child in value:
            yield from fields(child)


def bundle():
    manifest = json.loads(sealed(ROOT / "Seals.json", SEALS), object_pairs_hook=pairs)
    need(set(manifest) == {"Research.json", "Observations.json", "Detail.json",
                           "Round1.json", "Round2.json", "Round3.json"}, "Unexpected study files")
    data = {name: json.loads(sealed(ROOT / "one" / name, digest), object_pairs_hook=pairs)
            for name, digest in manifest.items()}
    research, obs, detail = (data[n + ".json"] for n in ("Research", "Observations", "Detail"))
    need(research["code"] == RELEASE and research["network_retries"] == 0, "Release")
    tree = ast.parse(sealed(ROOT / "release.py", RELEASE))
    # Read only constants and dictionary literals from the sealed source.
    init = {n.targets[0].id: n.value for n in tree.body
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
    def schedule(n):
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            return schedule(n.left) + schedule(n.right)
        need(isinstance(n, ast.Constant) and type(n.value) is str, "Nonliteral schedule")
        return n.value
    def values(name):
        call = init[name]
        need(isinstance(call, ast.Call) and ast.unparse(call.func) == "dict", name)
        return {k.arg: ast.literal_eval(k.value) for k in call.keywords}
    profile = values("REFERENCE")
    need(research["profile"] == profile and profile["cash"] == profile["equity"] == 10
         and profile["risk_mode"] == "fixed", "Reference size source")
    need(research["synthetic_sizing"] == profile | values("EIGHT")
         and research["synthetic_sizing"]["cash"] == 7.4, "Secondary size source")
    plan = schedule(init["METHODS"])
    need(list(plan) == research["scheduled"] and plan == "ABBABAABABBA", "Position schedule")
    need(all(obs[k] == research[k] for k in ("start_us", "until_us")), "Observation window")
    previous, cycles, requests = manifest["Research.json"], [], []
    for n in (1, 2, 3):
        name = f"Round{n}.json"
        block = data[name]
        need(block["previous"] == previous and block["halt"] is None, "Round link")
        need([c["position"] for c in block["cycles"]] == list(range(4*n-3, 4*n+1)), "Round order")
        cycles.extend(block["cycles"])
        requests.extend(block["requests"])
        previous = manifest[name]
    need(detail["authorization"] is False and detail["terminal"] == previous
         and detail["halt"] is None, "Terminal seal")
    need(cycles == obs["cycles"] and detail["requests"] == requests, "Round reconciliation")
    need(not ASSET_KEYS.intersection(fields(data)), "New retained evidence needs explicit reconciliation")
    return plan, cycles, detail


def index(rows):
    by_key = {(r["position"], r["slot"]): r for r in rows}
    need(len(by_key) == len(rows), "Duplicate position/slot")
    return by_key


def reconcile():
    plan, cycles, detail = bundle()
    diagnostic, timings = index(detail["diagnostics"]), index(detail["details"])
    expected = {(p, s) for p in range(1, 13) for s in range(1, 4)}
    need(set(diagnostic) == set(timings) == expected, "Missing assigned or skipped row")
    kinds = Counter(r["kind"] for r in detail["requests"])
    need(kinds == {"price": 4, "entry": 5} and detail["counts"]["entry"] == 5
         and detail["statuses"]["entry_200"] == 5, "Request counts")
    entries = index([r for r in detail["requests"] if r["kind"] == "entry"])
    assigned, seen, slots = [], set(), Counter()
    for cycle in cycles:
        pos = cycle["position"]
        method, bps = ("order", 74) if plan[pos-1] == "A" else ("build", 75)
        need([r["slot"] for r in cycle["rows"]] == [1, 2, 3], "Missing position")
        for row in cycle["rows"]:
            key = (pos, row["slot"])
            diag, timing = diagnostic[key], timings[key]
            new = row["coin"] not in seen
            seen.add(row["coin"])
            attempt = row["attempt"]
            need(row["selected"] is True and row["started"] is False and timing["measures"] is None,
                 "Changed enrolled-row format")
            # The initial started flag remains False. Identify actual starts
            # independently from the round requests and dispatch counters.
            need(timing["dispatches"] == int(key in entries) == int(attempt is not None),
                 "Counter mismatch")
            slots[(method, diag["reason"])] += 1
            if not new:
                need(attempt is None and row["preflight"] is None and diag["reason"] == "repeat",
                     "Repeat reused")
                continue
            if attempt is None:
                need(diag["reason"] == "safety_refused" and row["preflight"] is False
                     and diag["flags"]["safety"] is False, "Unassigned first appearance")
                continue
            need(diag["reason"] == "assigned" and row["preflight"] is True
                 and all(diag["flags"][k] is True for k in FLAGS), "Preflight proof")
            need(diag["votes"]["MIGRATION"] and diag["votes"]["RUG_GUARD"]
                 and not diag["faults"], "Missing independent checks")
            need((attempt["method"], attempt["bps"], attempt["amount"], attempt["event"]) ==
                 (method, bps, row["amount"], "entry_refused"), "Request assignment")
            need(cycle["screen_us"] <= entries[key]["us"] <= cycle["review_us"]
                 and timing["begin_ns"] <= entries[key]["ns"] <= timing["finish_ns"]
                 <= timing["review_ns"], "Request timing")
            assigned.append(dict(position=pos, slot=row["slot"], method=method,
                                 amount=row["amount"], target_8=diag["target_8"],
                                 chart=diag["chart_ready"], asset=None, paired=False))
    need(slots == {("order", "repeat"): 13, ("build", "repeat"): 15,
                   ("order", "safety_refused"): 1, ("build", "safety_refused"): 2,
                   ("order", "assigned"): 4, ("build", "assigned"): 1}, "Slot totals")
    need(len(seen) == 8 and len(assigned) == len(entries) == 5, "Appearance totals")
    need([(r["position"], r["slot"], r["amount"], r["target_8"]) for r in assigned] ==
         [(1, 2, 750000, 600000), (1, 3, 750000, 600000), (4, 3, 500000, 400000),
          (7, 2, 750000, 600000), (10, 3, 500000, 400000)], "Size mapping")
    return assigned


def interval(rows, *, require_chart=False):
    """Partial identification with unchanged assignments and no replacements."""
    need(all(r["asset"] in (None, "USDC", "WSOL") and type(r["chart"]) is bool
             and type(r["paired"]) is bool for r in rows), "Unknown evidence format")
    possible = [r for r in rows if r["chart"] or not require_chart]
    low = sum(r["asset"] == "USDC" for r in possible)
    high = sum(r["asset"] != "WSOL" for r in possible)
    pairs = sum(r["paired"] for r in rows)
    min_lost = pairs - sum(r["paired"] and r["asset"] != "WSOL" for r in possible)
    max_lost = pairs - sum(r["paired"] and r["asset"] == "USDC" for r in possible)
    return {"retain": [low, high], "exclude": [len(rows)-high, len(rows)-low],
            "verified_pairs_excluded": [min_lost, max_lost]}


def check():
    rows = reconcile()
    result = interval(rows)
    require_both = interval(rows, require_chart=True)
    need(result == {"retain": [0, 5], "exclude": [0, 5], "verified_pairs_excluded": [0, 0]},
         "Direct only bounds")
    need(require_both["retain"] == [0, 1] and require_both["exclude"] == [4, 5], "Chart bounds")
    # Negative control: a real verified pair on a non-direct market would be
    # discarded. No such pair was recorded in this closed study.
    control = [dict(asset="USDC", chart=True, paired=True),
               dict(asset="WSOL", chart=True, paired=True),
               dict(asset=None, chart=False, paired=True)]
    need(interval(control) == {"retain": [1, 2], "exclude": [1, 2],
                               "verified_pairs_excluded": [1, 2]}, "Known-outcome sensitivity")
    by_group = {f"{method}_{amount}": interval([
        r for r in rows if r["method"] == method and r["amount"] == amount
    ])["retain"] for method in ("order", "build") for amount in (500000, 750000)}
    return dict(positions=12, slots=36, first=8, repeated=28, safety_refused=3, assigned=5,
                assigned_chart_ready=1, known_quote_asset=0, paired=0,
                direct_only=result, retained_by_method_size=by_group, direct_and_chart=require_both)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
