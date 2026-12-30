"""Run only selected pure functions on frozen PIP-467 synthetic records."""
from __future__ import annotations

import ast
import builtins
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
CRITIC = HERE.parent
TEAM = CRITIC.parent
CONSUMER = TEAM / "next/core/health.py"
PRODUCER = TEAM.parent / "operator/staged/core/quote_monitor.py"
FROZEN = "31771da8c372ec2411101384dfb5b25fc31872c772f7171fab8cfef5fc1bf4cd"
VOCAB = frozenset(("pending", "stale", "invalid", "no_candidates", "skipped", "safety_skipped",
                   "failed", "expired", "recent", "legacy_recent", "legacy_unverified"))
KEYS = frozenset(("cycle", "at", "skipped", "requested", "failed", "complete", "fresh_until"))
BUILTINS = {key: getattr(builtins, key) for key in (
    "all", "any", "bool", "dict", "enumerate", "float", "frozenset", "int", "isinstance",
    "len", "list", "max", "min", "next", "range", "round", "set", "str", "sum", "tuple",
    "type", "zip", "abs", "sorted", "ValueError", "KeyError", "TypeError", "OverflowError")}


def require(ok, note):
    if not ok:
        raise ValueError(note)


def bounded(path):
    require(path.is_file() and 0 < path.stat().st_size < 150_000, "missing or oversized " + path.name)
    return path.read_bytes()


def originals():
    raw = bounded(TEAM / "Original.json")
    require(sha256(raw).hexdigest() == FROZEN, "baseline manifest changed")
    pins = json.loads(raw)
    for name, digest in pins.items():
        path = (TEAM / name).resolve()
        require(path.is_relative_to(TEAM), "baseline path mismatch")
        require(sha256(bounded(path)).hexdigest() == digest, "baseline changed " + name)
    return len(pins)


def snippets(source, target):
    """Take an entry point and its local helper definitions without module startup."""
    tree = ast.parse(source)
    candidates = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            candidates[node.name] = node
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            candidates[node.targets[0].id] = node
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            candidates[node.target.id] = node
    require(target in candidates, "missing entry point")
    seen, wanted = set(), {target}
    while wanted:
        name = wanted.pop()
        seen.add(name)
        for elem in ast.walk(candidates[name]):
            if isinstance(elem, ast.Name) and isinstance(elem.ctx, ast.Load) and elem.id in candidates:
                if elem.id not in seen:
                    wanted.add(elem.id)
            require(not isinstance(elem, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal)),
                    "unexpected local import or nonlocal mutation")
            if isinstance(elem, ast.Attribute):
                require(not elem.attr.startswith("__"), "unexpected private member")
    selected = [n for name, n in candidates.items() if name in seen]
    require(len(selected) < 40, "unexpectedly broad helper scope")
    return ast.Module(body=selected, type_ignores=[])


def build(monitor_raw, health_raw, matrix, oracle=None):
    common = {"math": math, "isfinite": math.isfinite, "QUOTE_TTL": 60, "__builtins__": BUILTINS}
    if oracle is None:
        producer = common.copy()
        exec(compile(snippets(monitor_raw, "validated_monitor"), "<isolated validator>", "exec"), producer)
        validator = producer["validated_monitor"]
    else:
        validator = oracle
    read_env = dict(common, AGENTS=matrix["ROLES"], validated_monitor=validator, re=re)
    deps = bounded(TEAM / "Dependencies.txt")
    exec(compile(deps, "<archived worker helpers>", "exec"), read_env)
    exec(compile(snippets(health_raw, "health"), "<isolated reader>", "exec"), read_env)
    return validator, read_env


def state_ok(label):
    return type(label) is str and label in VOCAB


def validate_one(validate, sample):
    copy = deepcopy(sample)
    try:
        validated = validate(copy)
    except Exception as exc:
        return "error:" + type(exc).__name__
    if copy != sample:
        return "mutated"
    if type(validated) is not dict:
        return "invalid-type"
    if not validated:
        return False
    original = sample.get("quote_monitor")
    if set(validated) != KEYS or type(original) is not dict:
        return "unsafe-shape"
    if any(key not in original or validated[key] != original[key] for key in KEYS):
        return "changed-value"
    if any(type(validated[key]) is not int or not 0 <= validated[key] < 2**63
           for key in ("cycle", "skipped", "requested", "failed", "complete")):
        return "unsafe-count"
    if any(type(validated[key]) not in (int, float) or not 0 <= validated[key] < 10**11
           for key in ("at", "fresh_until")):
        return "unsafe-time"
    return True


def compare(validator, env, corpus, public):
    outcomes = corpus["evaluate"](env)
    require(len(outcomes) == 118, "fixture count")
    for (case, sample), row in zip(corpus["samples"](), outcomes, strict=True):
        require(case["name"] == row["name"], "fixture identity")
        validated = validate_one(validator, sample)
        row["accepted"] = validated
        row["validator"] = ("error" if type(validated) is not bool else
                            "unspecified" if case["valid"] is None else
                            "match" if validated is case["valid"] else "conflict")
        try:
            response = corpus["MATRIX"]["report"](env, sample)
            public["allowlist"](response, {"jupiter_quote_state": state_ok})
            row["state"] = response["jupiter_quote_state"]
        except Exception as exc:
            row["state"] = "error:" + type(exc).__name__
    return outcomes


def evaluate(monitor_raw, health_raw, oracle=None):
    count = originals()
    corpus = runpy.run_path(str(CRITIC / "compare.py"))
    public = runpy.run_path(str(CRITIC / "public_fields.py"))
    validator, env = build(monitor_raw, health_raw, corpus["MATRIX"], oracle)
    rows = compare(validator, env, corpus, public)
    checks = public["evaluate"](env, additional={"jupiter_quote_state": state_ok})
    require(len(checks) == 17, "public fixture count")
    for (name, status), item in zip(public["challenges"](), checks, strict=True):
        require(name == item["name"], "public fixture identity")
        item["monitor_accepted"] = validate_one(validator, status)
        item["state"] = corpus["MATRIX"]["report"](env, status)["jupiter_quote_state"]
        require(state_ok(item["state"]), "unbounded public label")
    return dict(original_files=count, source_sha256={
        "validator": sha256(monitor_raw).hexdigest() if oracle is None else "fixture oracle only",
        "consumer": sha256(health_raw).hexdigest()},
        quote_summary=corpus["summary"](rows), validator_summary=dict(Counter(x["validator"] for x in rows)),
        state_summary=dict(Counter(x["state"] for x in rows)), rows=rows, public=checks)


def staged():
    return evaluate(bounded(PRODUCER), bounded(CONSUMER))


def summary(result):
    return {k: v for k, v in result.items() if k not in ("rows", "public")} | {
        "public_checks": len(result["public"]),
        "conflicts": [row["name"] for row in result["rows"] if row["validator"] not in ("match", "unspecified")
                      or row["outcome"] not in ("match", "unspecified") or not state_ok(row["state"])],
        "unsafe_validator_results": [r["name"] for r in result["public"]
                                     if type(r["monitor_accepted"]) is not bool]}


if __name__ == "__main__":
    print(json.dumps(summary(staged()), sort_keys=True))
