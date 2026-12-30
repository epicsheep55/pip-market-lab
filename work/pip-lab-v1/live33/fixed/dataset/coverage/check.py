"""Artificial response and route guards. Only pinned predicate expressions execute."""

import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

LIVE = Path(__file__).resolve().parents[3]
PINS = {
    "operator/trial02/data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "operator/trial02/data/market_checks.py": "776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635",
    "field/routing/split_detail.py": "d1c380a1ffc7434573cc3232632973e1076b2a9244eeda525badf262757863ca",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def definitions():
    modules = []
    for path, digest in PINS.items():
        data = (LIVE / path).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, "source changed")
        modules.append(ast.parse(data))
    quotes, market, routing = modules
    scope = {"__builtins__": {}, "int": int, "dict": dict, "type": type, "list": list, "max": max}
    # Reuse the frozen, pure split classifier verbatim. No application import.
    exec(compile(routing, "<split_detail>", "exec"), scope)
    expressions = {}
    for tree, name, lines in ((market, "_request", (81, 94)), (quotes, "_route", (207,))):
        fn, = [x for x in tree.body if getattr(x, "name", None) == name]
        for n in ast.walk(fn):
            if isinstance(n, ast.If) and n.lineno in lines:
                expressions[n.lineno] = (compile(ast.Expression(n.test), "<guard>", "eval"),
                                         ast.literal_eval(n.body[0].exc.args[0]))
    require(sorted(expressions) == [81, 94, 207], "changed predicate site")
    require(expressions[81][1] == expressions[94][1] == "stale or invalid response"
            and expressions[207][1] == "unsupported route split", "changed public reason")
    return scope, expressions, quotes, market


def exercise(scope, guards, *, age=0, date=0, elapsed=0, encoding="identity", step=None):
    """Common header, EOF and split guards, assuming earlier unrelated gates pass."""
    env = dict(scope, age=age, elapsed_ns=elapsed, ttl=8, _LIMIT=196608,
               r=SimpleNamespace(headers={"content-encoding": encoding, "date": date}),
               time=SimpleNamespace(time=lambda: 100),
               parsedate_to_datetime=lambda age: SimpleNamespace(timestamp=lambda: 100 - age))
    header, reason = guards[81]
    if eval(header, env):
        # A failed header gate is not in itself proof of old data.
        if age > 8 or env.get("date_age", 0) > 8:
            return reason, "age_over_limit", None
        return reason, "header_invalid", None
    body, reason = guards[94]
    if eval(body, env):
        return reason, "clock_invalid" if elapsed < 0 else "transfer_expired", None
    split, reason = guards[207]
    if step is not None and eval(split, dict(env, step=step, bps=step["bps"])):
        return reason, "split_refused", scope["split_detail"](step)
    return None, "guards_only", None


def followup(scope, guards, quotes, market):
    """Check control flow, then keep only bounded failure details for either side."""
    request, = [n for n in market.body if getattr(n, "name", None) == "_request"]
    transfer, = [n for n in ast.walk(request) if isinstance(n, ast.AsyncFor)]
    require(81 < transfer.lineno <= transfer.end_lineno < 94, "EOF must precede elapsed guard")
    funcs = {n.name: n for n in quotes.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    leg = funcs["_leg"]
    calls = [n for n in ast.walk(leg) if isinstance(n, ast.Call)]
    requests = [n for n in calls if ast.unparse(n.func) == "_request"]
    routes = [n for n in calls if ast.unparse(n.func) == "_route"]
    require(sorted(n.lineno for n in requests) == [268, 301]
            and all(any(k.arg == "ttl" and ast.literal_eval(k.value) == 8 for k in n.keywords)
                    for n in requests) and sorted(n.lineno for n in routes) == [272, 324],
            "Build or Order sequence")
    preview, = [n for n in leg.body if isinstance(n, ast.If) and n.lineno == 263]
    require(isinstance(preview.body[-1], ast.Return) and preview.end_lineno < 301,
            "Build cannot fall through to Order")
    require([ast.unparse(h.type) for h in ast.walk(leg) if isinstance(h, ast.ExceptHandler)]
            == ["_BridgeMismatch"], "generic refusal intercepted in leg")
    handler, = [h for h in ast.walk(funcs["enrich_quotes"]) if isinstance(h, ast.ExceptHandler)
                and ast.unparse(h.type) == "Unavailable"]
    require(isinstance(handler.body[-1], ast.Return) and not any(
        isinstance(n, ast.Await) for n in ast.walk(handler)), "unexpected retry on refusal")
    label, = [n.value for n in handler.body[-1].value.keywords if n.arg == "quote_status"]
    require(ast.unparse(label) == "f'{leg} {why}'", "failure prefix")
    formatting = compile(ast.Expression(label), "<public reason>", "eval")
    clear_call, = [n for n in ast.walk(funcs["clear_quote"]) if isinstance(n, ast.Call)]
    cleared = {k.arg: ast.literal_eval(k.value) for k in clear_call.keywords if k.arg != "quote_status"}
    require(cleared.get("quote_full") is False and all(cleared[k] is None for k in
            ("quote_at", "exit_quote_at", "entry_quote_raw", "tokens_quote_raw", "return_quote_raw")),
            "unusable legs must be cleared")
    invalid_split = {"bps": None, "candidateSwaps": [{}]}
    checks = [
        ("age_before_encoding", dict(age=9, encoding="gzip", elapsed=1), "age_over_limit"),
        ("encoding_before_date", dict(encoding="gzip", date=9, elapsed=1), "header_invalid"),
        ("date_before_eof", dict(date=9, elapsed=1), "age_over_limit"),
        ("eof_before_split", dict(date=8, elapsed=1), "transfer_expired"),
        ("split_at_boundary", dict(date=8), "split_refused"),
    ]
    labeled = {}
    for case, values, expected in checks:
        reason, stage, detail = exercise(scope, guards, step=invalid_split, **values)
        require(stage == expected and detail == ("bps_null" if stage == "split_refused" else None),
                "first failure changed")
        labels = {side: eval(formatting, {"__builtins__": {}, "leg": side, "why": reason})
                  for side in ("entry", "exit")}
        labeled[case] = {"stage": stage, "split_detail": detail, "labels": labels}
    return labeled


def check():
    scope, guards, quotes, market = definitions()
    alt = {"bps": 10000, "candidateSwaps": [{}]}
    malformed = {"bps": None, "candidateSwaps": [{}]}
    fixtures = [
        ("fresh_encoding_failure", dict(encoding="gzip"), "header_invalid", None),
        ("old_age", dict(age=9), "age_over_limit", None),
        ("old_date", dict(date=9), "age_over_limit", None),
        ("future_date", dict(date=-6), "header_invalid", None),
        ("exact_boundary", dict(age=7, elapsed=1000000000), "guards_only", None),
        ("late_transfer", dict(age=7, elapsed=1000000001), "transfer_expired", None),
        ("clock_reversal", dict(elapsed=-1), "clock_invalid", None),
        ("split_null_first", dict(step=malformed), "split_refused", "bps_null"),
        ("split_alternatives", dict(step=alt), "split_refused", "candidates_present"),
        ("old_before_split", dict(age=9, step=alt), "age_over_limit", None),
        ("transfer_before_split", dict(date=8, elapsed=1, step=malformed), "transfer_expired", None),
        ("exact_boundary_then_split", dict(date=8, step=alt), "split_refused", "candidates_present"),
    ]
    result = {}
    for name, values, expected, detail in fixtures:
        label, stage, split = exercise(scope, guards, **values)
        require((stage, split) == (expected, detail), name)
        result[name] = (label, stage, split)
    # Failed rule: infer expiration or the split subtype from the public label.
    require(result["fresh_encoding_failure"][0] == result["late_transfer"][0]
            and result["fresh_encoding_failure"][1] != result["late_transfer"][1],
            "expected stale/invalid collision")
    require(result["split_null_first"][0] == result["split_alternatives"][0]
            and result["split_null_first"][2] != result["split_alternatives"][2],
            "expected split collision")
    return {"synthetic_cases": len(result), "failed_label_inferences": 2,
            "precedence": followup(scope, guards, quotes, market),
            "details": {name: {"stage": stage, "split_detail": detail}
                        for name, (_, stage, detail) in result.items()},
            "applications_started": 0, "requests": 0, "pair_credit": 0}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
