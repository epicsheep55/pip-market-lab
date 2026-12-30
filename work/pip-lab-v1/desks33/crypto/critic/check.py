"""Read once, verify closed anonymous records, and challenge the pure ballot arithmetic."""
import ast
from collections import Counter, namedtuple
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, localcontext
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace

LAB = Path(__file__).resolve().parents[3] / "live33/fixed/operator"
ONE = LAB / "sixty/one"
SEAL = "8246b16c5cb2cd23e4458d2b8afd53d681494ca331f9b2fa164911b75bbaee1e"
PINS = {
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "core/voting_engine.py": "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "agents/strength.py": "47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036",
}


def _strict(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("repeated JSON field")
    return d


def _rules():
    """Extract pinned pure functions. No project imports, history, services or market code."""
    namespace = {"Decision": namedtuple("Decision", "votes yes vetoes approved faults")}
    for rel, expected in PINS.items():
        raw = (LAB / "trial03" / rel).read_bytes()
        assert sha256(raw).hexdigest() == expected
        for node in ast.parse(raw).body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in (
                    "ROLE_NAMES", "AGENTS", "VETOES", "APPROVALS", "REQUIRED"):
                exec(ast.unparse(node), namespace)
            if isinstance(node, ast.FunctionDef) and node.name in (
                    "vote", "missing", "valid", "tally", "qualified"):
                exec("from __future__ import annotations\n" + ast.unparse(node), namespace)
    return namespace


def _truth(r):
    ids = r["AGENTS"]
    assert len(set(ids)) == len(ids) == 12 and r["APPROVALS"] == 10
    veto = {"RUG_GUARD", "MACRO_CHIEF"}
    required = veto | {"MIGRATION", "LIQUIDITY_WARDEN", "SNIPER_EXEC",
                       "POSITION_SIZER", "EXIT_MANAGER", "DEV_WATCHER"}
    assert r["VETOES"] == veto and r["REQUIRED"] == required
    numeric = ordinary = additional = 0
    for bits in range(4096):
        yes = {role for i, role in enumerate(ids) if bits & (1 << i)}
        ballots = [dict(agent=name, vote="YES" if name in yes else "NO",
                        confidence=1, reason="truth table") for name in reversed(ids)]
        d = r["tally"](ballots)
        enough = len(yes) >= 10
        assert d.yes == len(yes) and not d.faults and set(d.vetoes) == veto - yes
        assert d.approved == (enough and veto <= yes)
        assert r["qualified"](d) == (enough and required <= yes)
        numeric += enough
        ordinary += d.approved
        additional += r["qualified"](d)
    assert (numeric, ordinary, additional) == (79, 56, 11)
    # The final pattern had all 12 YES. Even eleven valid YES cannot cure a fault.
    malformed = [(ballots[1:], ()), (ballots + ballots[:1], ()),
                 (ballots + [ballots[0] | {"agent": "UNRECOGNIZED"}], ()),
                 (ballots, ("prior error",)), (ballots + [None], ())]
    for patch in ({"confidence": True}, {"confidence": 101}, {"reason": " "},
                  {"vote": True}, {"vote": "yes"}, {"extra": 0}):
        malformed.append(([ballots[0] | patch] + ballots[1:], ()))
    for votes, faults in malformed:
        decision = r["tally"](votes, faults)
        assert decision.yes >= 10 and decision.faults and not decision.approved
        assert not r["qualified"](decision)
    return dict(combinations=4096, numeric=numeric, after_veto=ordinary,
                also_required=additional, malformed_or_faulted=len(malformed))


def _summarize(key):
    flags, faults = key
    support = {name for name, passed in flags if passed}
    missing = {"RUG_GUARD", "MACRO_CHIEF"} - support
    return len(support), sorted(missing), bool(len(support) >= 10 and not missing and not faults)


def _reuse_key(row):
    # Logical identity guard for counterexamples. An issuer is never a mint key.
    return tuple(row[k] for k in ("coin", "pool", "position", "slot", "amount", "bps"))


def _sizing(saved):
    """Run the success-path plan calls on captured inputs. No engine, prices or requests."""
    raw = (LAB / "sixty/v4.py").read_bytes()
    assert sha256(raw).hexdigest() == saved["Research"]["code"] == (
        "c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f")
    def need(condition):
        assert condition
    g = dict(Decimal=Decimal, ROUND_CEILING=ROUND_CEILING, ROUND_DOWN=ROUND_DOWN,
             localcontext=localcontext, Mapping=Mapping, re=re, math=math,
             dataclass=dataclass, need=need)
    def take(tree, names):
        for n in tree.body:
            label = getattr(n.targets[0], "id", None) if isinstance(n, ast.Assign) else getattr(n, "name", None)
            if label in names:
                exec(ast.unparse(n), g)
    def trial(rel, pin, names):
        body = (LAB / "trial03" / rel).read_bytes()
        assert sha256(body).hexdigest() == pin
        take(ast.parse(body), names.split())
    trial("core/models.py", PINS["core/models.py"], "GAS_USD SWAP_FEE_PCT Plan")
    trial("agents/common.py", PINS["agents/common.py"], "number")
    trial("core/limits.py", "17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb",
          "FIXED BALANCE BUDGET FLOOR MIN_ENTRY MAX_ENTRY Limits _FIXED _CAPITAL balance_limits limits_for")
    g["Candidate"] = SimpleNamespace
    trial("agents/trade.py", "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
          "make_plan plan_and_limits")
    tree = ast.parse(raw)
    take(tree, {"REFERENCE", "EIGHT", "features", "sized", "amount"})
    assert g["EIGHT"] == saved["Research"]["profile"] and g["REFERENCE"] == saved["Research"]["transport"]
    # Extract the exact check and target expression, keeping short-circuit evaluation.
    first = next(n for n in ast.walk(tree) if isinstance(n, ast.Expr) and n.lineno == 958)
    last = next(n for n in ast.walk(tree) if isinstance(n, ast.keyword)
                and n.lineno == 962 and n.arg == "target_8")
    before = compile(ast.unparse(first), "<archived-validation>", "exec")
    target = compile(ast.unparse(last.value), "<archived-target>", "eval")
    make, amount = g["make_plan"], g["amount"]
    calls = []
    def counted(token, book):
        assert book is g["EIGHT"] or book is g["REFERENCE"]
        calls.append("8" if book is g["EIGHT"] else "10")
        return make(token, book)
    g["make_plan"] = counted
    baseline = proposed = 0
    for info in saved["Detail"]["diagnostics"]:
        token = SimpleNamespace(source="live", **info["features"])
        # The engine's full Plan was not retained. Supply an independent typed check value.
        plan = make(token, g["EIGHT"].copy())
        slot = info["slot"]
        row = saved[f"Cut{info['position']:02d}"]["original"][slot-1]["original"]
        scope = dict(token=token, info=info, plan=plan, slot=slot, start={slot: row},
                     decision=SimpleNamespace(votes=info["votes"], approved=False))
        calls.clear()
        exec(before, g, scope)
        old = eval(target, g, scope)
        assert calls == ["8", "8", "10", "8"]
        baseline += len(calls)
        calls.clear()
        eight = counted(token, g["EIGHT"])
        assert plan == eight and amount(plan) == row["amount"]
        ref = counted(token, g["REFERENCE"])
        assert g["features"](token) == info["features"]
        assert old == amount(eight) == info["target_8"]
        assert amount(ref) == info["target_10"] != old
        assert int(Decimal(str(eight.gas_usd))*1000000) == info["gas_micro"]
        assert calls == ["8", "10"]
        proposed += len(calls)
        # Separate challenge computations are outside both sizing counts.
        unknown_source = SimpleNamespace(source=None, **info["features"])
        assert make(unknown_source, g["EIGHT"]) == eight and make(unknown_source, g["REFERENCE"]) == ref
        # Equal amount does not suffice for the independent Plan comparison.
        altered = replace(plan, gas_usd=plan.gas_usd + .01)
        assert amount(altered) == amount(plan) and altered != eight
    assert (baseline, proposed) == (144, 72)
    return dict(local_original=baseline, local_proposed=proposed, rows_checked=36,
                equal_amount_changed_fee_rejected=36, different_profile_targets=36)


def check():
    rules = _rules()
    data = {f.stem: f.read_bytes() for f in sorted(ONE.glob("*.json"))}
    hashes = {k: sha256(v).digest() for k, v in data.items()}
    assert len(data) == 18 and sha256(b"".join(hashes.values())).hexdigest() == SEAL
    saved = {k: json.loads(v, object_pairs_hook=_strict) for k, v in data.items()}
    profile, transport = (saved["Research"][k] for k in ("profile", "transport"))
    assert (profile["capital_exact"], profile["cash"], transport["cash"]) == ("8.00", 7.4, 10.0)
    assert all(p["reference_only"] and not (p["armed"] or p["connected"] or p["authorized"])
               for p in (profile, transport))
    d, cycles = saved["Detail"], saved["Observations"]["cycles"]
    assert not d["authorization"] and not d["guard"] and not d["problems"]
    assert len(cycles) == len(d["screens"]) == 12
    assert len(d["details"]) == len(d["diagnostics"]) == 36
    assert sum(d["counts"].values()) == 99
    assert all(d["statuses"][k + "_200"] == v for k, v in d["counts"].items())
    rounds = [saved[f"Round{i}"] for i in (1, 2, 3)]
    assert [c for item in rounds for c in item["cycles"]] == cycles
    requests = [x for item in rounds for x in item["requests"]]
    assert requests == d["requests"]
    assert Counter(r["kind"] for r in requests) == {"price": 3, "entry": 3, "sale": 1}
    first, groups, causes, attempts = {}, {}, Counter(), Counter()
    elapsed, mismatches, controls = [], 0, 0
    for pos, cycle in enumerate(cycles, 1):
        label = f"Cut{pos:02d}"
        cut = saved[label]
        assert d["cuts"][pos-1] == {"digest": hashes[label].hex(), "position": pos}
        assert cycle["position"] == cut["position"] == pos
        assert len(cycle["rows"]) == len(cut["original"]) == 3
        for slot, (row, frozen) in enumerate(zip(cycle["rows"], cut["original"]), 1):
            index = 3 * (pos-1) + slot-1
            facts, diag = d["details"][index], d["diagnostics"][index]
            assert row["slot"] == slot and row["selected"] and not row["started"]
            assert frozen["original"] == row | {"attempt": None}
            assert all(diag[k] == v for k, v in frozen["inputs"].items())
            assert all((x["position"], x["slot"]) == (pos, slot) for x in (diag, facts))
            assert facts["fresh_all"] is False and facts["measures"] is None
            assert diag["target_8"] == row["amount"] != diag["target_10"]
            votes = diag["votes"]
            assert votes.keys() == set(rules["AGENTS"]) and all(type(v) is bool for v in votes.values())
            assert type(diag["faults"]) is int and diag["faults"] == 0
            key = (tuple(sorted(votes.items())), diag["faults"])
            if key not in groups:
                groups[key] = _summarize(key)
            assert groups[key] == _summarize(key)
            assert groups[key][0] == diag["yes"] and "MACRO_CHIEF" in groups[key][1]
            assert not groups[key][2]
            causes[diag["reason"]] += 1
            coin, pool = row["coin"], row["pool"]
            if coin in first:
                old, old_detail = first[coin]
                assert diag["reason"] == "repeat" and row["preflight"] is None
                assert pool == old["pool"] and not diag["flags"] and diag["bps"] is None
                mismatches += row["amount"] != old["amount"]
                if old["attempt"]:
                    wall, tick = old_detail["handshakes"]["entry"]
                    ages = (cycle["screen_us"] * 1000 - wall, cycle["screen_ns"] - tick)
                    assert min(ages) > 12_000_000_000 and row["amount"] != old["amount"]
                    elapsed.append(ages)
            else:
                first[coin] = row, facts
                assert diag["reason"] != "repeat" and type(row["preflight"]) is bool
            sent = [req for req in requests if (req["position"], req["slot"]) == (pos, slot)]
            assert len(sent) == facts["dispatches"]
            if not row["attempt"]:
                assert not sent and row["preflight"] is not True
                continue
            a = row["attempt"]
            assert row["preflight"] and diag["reason"] == "assigned"
            assert a["amount"] == sent[0]["amount"] == row["amount"] == 600000
            assert a["bps"] == 74 and a["method"] == "order"
            assert sent[0]["kind"] == "entry"
            attempts[a["reason"]] += 1
            amounts = facts["amounts"]
            assert all(q["amount"] == amounts[q["kind"]][0] and q["bps"] == 74 for q in sent)
            if a["event"] == "entry_refused":
                assert len(sent) == 1 and "sale" not in amounts and facts["entry_ok_ns"] is None
            else:
                assert a["event"] == "sale_refused" and sent[1]["kind"] == "sale"
                assert amounts["entry"][1] != amounts["entry"][2] == sent[1]["amount"] == 614086023
            probe = dict(row, position=pos, bps=74, issuer="same")
            for patch in (dict(coin=None), dict(coin=coin+100), dict(pool=pool+100),
                          dict(position=pos+1), dict(amount=diag["target_10"]), dict(bps=75)):
                assert _reuse_key(probe) != _reuse_key(probe | patch)
                controls += 1
    assert causes == dict(repeat=25, assigned=3, issuer_scope_unknown=2, issuer_alias_unresolved=3,
                          safety_refused=2, unsupported_amount=1)
    assert attempts == dict(exit_response=1, entry_impact=1, entry_wrong_pool=1)
    assert len(first) == 11 and len(groups) == 2 and mismatches == len(elapsed) == 8
    assert Counter(x["yes"] for x in d["diagnostics"]) == {0: 32, 2: 4}
    assert Counter((x["target_8"], x["target_10"], x["gas_micro"]) for x in d["diagnostics"]) == {
        (400000, 500000, 30000): 32, (400000, 500000, 20000): 1, (600000, 750000, 20000): 3}
    return dict(positions=12, selected=36, first_seen=len(first), repeat=causes["repeat"],
                assigned=3, missing_sale=2, refused_sale=1, verified=0,
                reported_requests=99, reusable_market_requests=0,
                stale_and_changed_size=len(elapsed), min_elapsed_ns_by_clock=list(map(min, zip(*elapsed))),
                flags_checked=432, distinct_summary_keys=len(groups), separate_local_reductions=36,
                identity_counterexamples=controls, synthetic_ballots=_truth(rules), sizing=_sizing(saved))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
