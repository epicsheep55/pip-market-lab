"""Check trial01 source declarations and fictional Evidence cases. No app imports or logs."""

import ast
import hashlib
import json
from decimal import Decimal
from pathlib import Path

LIVE = Path(__file__).resolve().parents[2]
PINS = {
    "core/pipeline.py": "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/evidence_status.py": "db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "Market.json": "3e0d7915099e2224a36d12e76ab38d896edfb4e8192b05b3d04d7f1e93d90ea2",
}


def require(test, detail):
    if not test:
        raise ValueError(detail)


def source(name):
    path = LIVE / ("evidence50" if name == "Market.json" else "operator/trial01") / name
    with path.open("rb") as f:
        raw = f.read(64000)
    require(hashlib.sha256(raw).hexdigest() == PINS[name], "source drift " + name)
    return json.loads(raw) if name == "Market.json" else ast.parse(raw)


def single(nodes):
    result, = nodes
    return result


def named(tree, name):
    return single(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                  ast.ClassDef)) and n.name == name)


def assigned(tree, name):
    return single(n.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
                  and len(n.targets) == 1 and ast.unparse(n.targets[0]) == name)


def schema(node):
    require(isinstance(node, ast.Dict), "expected record literal")
    return {ast.literal_eval(key) if key is not None else "**": ast.unparse(value)
            for key, value in zip(node.keys, node.values, strict=True)}


def contains(node, expression):
    target = ast.dump(ast.parse(expression, mode="eval").body)
    return any(ast.dump(n) == target for n in ast.walk(node))


def check():
    pipe, models = source("core/pipeline.py"), source("core/models.py")
    proof = source("agents/proof.py")
    describe = named(source("core/evidence_status.py"), "describe")
    process = named(pipe, "process")
    require(contains(pipe, 'state / "decisions.jsonl"') and contains(process, "append(self.log, record)"),
            "archive writer")
    record = schema(assigned(process, "record"))
    require(record == {"**": "scan", "event": "event", "mode": "self.mode",
                       "plan": "asdict(plan)", "evidence": "asdict(token)"}, "record binding")
    scan = schema(assigned(process, "scan"))
    emit = {"at": "at", "cycle": "self.cycle", "mint": "token.mint", "source": "token.source",
            "amount": "plan.amount", "votes": "decision.votes", "yes": "decision.yes",
            "vetoes": "decision.vetoes", "faults": "decision.faults", "approved": "decision.approved",
            "evidence_hash": "fingerprint(asdict(token))", "**": "describe(token, plan, at)"}
    require(emit.items() <= scan.items(), "candidate or ballot binding changed")
    require(contains(process, "zip(scans, pair_times)") and any(
            isinstance(n, ast.Assign) and ast.unparse(n) == "at = clock()" for n in ast.walk(process)),
            "clock paths")
    require("preview" in ast.unparse(assigned(process, "event")), "preview event")
    display = schema(single(n.value for n in ast.walk(describe) if isinstance(n, ast.Return)))
    require(display["quote_coverage"] == "not route"
            and ast.unparse(assigned(describe, "route")) == "quote_problem(c, p, now)", "coverage")
    classes = {name: {n.target.id: ast.unparse(n.annotation) for n in named(models, name).body
                      if isinstance(n, ast.AnnAssign)}
               for name in ("Candidate", "Plan", "Vote", "Decision")}
    evidence = classes["Candidate"]
    needed = ("mint pair source dex_id quote_mint observed_at quote_mint_in_scope quote_pool "
              "quote_full quote_status quote_at exit_quote_at entry_quote_raw tokens_quote_raw "
              "return_quote_raw audit_at macro_at").split()
    require(set(needed) <= evidence.keys() and classes["Plan"]["amount"] == "float", "candidate fields")
    require(all(evidence[name] == "int | None" for name in needed if name.endswith("_raw")), "units")
    require(set(classes["Vote"]) == {"agent", "vote", "confidence", "reason"}
            and "binding" in classes["Decision"] and "binding" not in scan, "vote declaration")
    vetoes = sorted(ast.literal_eval(assigned(models, "VETOES").args[0]))
    require(vetoes == ["MACRO_CHIEF", "RUG_GUARD"] and ast.literal_eval(assigned(models, "APPROVALS")) == 10,
            "veto or approval roles")
    validator = named(proof, "quote_problem")
    for expression in ("c.quote_full is not True", "c.quote_status != 'verified'",
                       "c.quote_pool != c.pair", "c.quote_mint_in_scope != c.mint",
                       "fresh(c.quote_at, now, QUOTE_TTL)", "fresh(c.exit_quote_at, now, QUOTE_TTL)",
                       "0 <= c.exit_quote_at - c.quote_at <= 12",
                       "Decimal(str(p.amount)) * 1000000 != c.entry_quote_raw",
                       "(c.entry_quote_raw, c.tokens_quote_raw, c.return_quote_raw)"):
        require(contains(validator, expression), "quote guard changed")
    require(ast.literal_eval(assigned(proof, "QUOTE_TTL")) == 60, "quote TTL")
    # Matching displayed cents cannot distinguish a one-millionth change.
    require(format(Decimal(".500001"), ".2f") == format(Decimal(".5"), ".2f")
            and Decimal(".500001") * 1000000 != Decimal(".5") * 1000000 == 500000, "unit example")
    absent = ("run_id", "request_id", "provider_id", "http_observed", "exit_input_raw",
              "entry_receipt_id", "exit_receipt_id", "ballot_at", "candidate_count")
    emitted = set(record) | set(scan) | set(display) | set(evidence) | set(classes["Vote"]) | set(classes["Plan"])
    require(not emitted.intersection(absent), "recheck missing field conclusions")
    market = source("Market.json")
    cases = {r["case"]: r for r in market["cases"]}
    require(market["fictional"] is True and market["live_authority"] is False
            and market["credit_added"] == market["verified_trades"] == 0 and len(cases) == 18,
            "fictional scope")
    require(cases["reader_reached"]["requested"] is True and cases["reader_reached"]["http_observed"] is None
            and cases["reader_local_refusal"]["http_observed"] is False
            and cases["independent_reference"]["requested"] is False
            and cases["covered_summary"]["safety"] == "unconfirmed"
            and cases["veto_with_pair"]["exercise_step"] == 1
            and cases["other_amount"]["diagnostic"] == "wrong_size", "provider/candidate distinction")
    return {
        "scope": "trial01 source declarations and fictional cases only",
        "record": "The writer also emits previews and unrelated events. Exclude those before candidate review.",
        "same_row": ["cycle", "at", "mode", "source", "mint", "evidence.pair", "plan.amount",
                     "evidence_hash", "votes", "vetoes", "faults", "approved"],
        "checks": ["mint = evidence.mint = evidence.quote_mint_in_scope",
                   "nonempty evidence.pair = evidence.quote_pool",
                   "amount = plan.amount, exact millionths = evidence.entry_quote_raw",
                   "both risk ballots must independently say YES on this row, without faults or vetoes"],
        "target_usdc_millionths": 500000, "risk_roles": vetoes,
        "nested_clocks": ["observed_at", "quote_at", "exit_quote_at", "audit_at", "macro_at"],
        "quote_ttl_seconds": 60, "ordered_pair_max_seconds": 12,
        "absent_fields": list(absent),
        "limits": ["The evidence fingerprint covers the candidate only.",
                   "The row clock records the review. Quote clocks are nested under evidence.",
                   "Candidate timestamps and quote summaries cannot prove dispatch or two retained replies.",
                   "The pool quote asset alone cannot identify the reader's input asset.",
                   "A cycle number alone cannot prove a complete population or a unique run.",
                   "Risk ballots have no separate timestamps or independent receipt binding."],
        "market_cases": len(cases), "credit_added": 0, "live_authority": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
