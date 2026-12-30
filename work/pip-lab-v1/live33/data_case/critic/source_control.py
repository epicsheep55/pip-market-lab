"""Read only the fictional Evidence contract and selected frozen trial definitions."""
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace


BASE = Path(__file__).resolve().parents[2]
PROOF = "operator/trial01/agents/proof.py"
COMMON = "operator/trial01/agents/common.py"
PIPELINE = "operator/trial01/core/pipeline.py"
MARKET = "evidence50/Market.json"
PINS = {
    PROOF: "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    COMMON: "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    PIPELINE: "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
    MARKET: "3e0d7915099e2224a36d12e76ab38d896edfb4e8192b05b3d04d7f1e93d90ea2",
}


def need(condition):
    if not condition:
        raise ValueError("source contract mismatch")


def read(name):
    raw = (BASE / name).read_bytes()
    need(sha256(raw).hexdigest() == PINS[name])
    return raw.decode("utf-8")


def check():
    # Only the four pure definitions are loaded. No trial module initialization.
    ns = dict(Decimal=Decimal, Candidate=SimpleNamespace, Plan=SimpleNamespace)
    for path, allowed in ((COMMON, {"fresh", "number"}), (PROOF, {"count", "quote_problem"})):
        parsed = ast.parse(read(path))
        functions = [node for node in parsed.body
                     if isinstance(node, ast.FunctionDef) and node.name in allowed]
        need(len(functions) == len(allowed))
        if path == PROOF:
            ttl, = [node for node in parsed.body if isinstance(node, ast.Assign)
                    and getattr(node.targets[0], "id", None) == "QUOTE_TTL"]
            ns["QUOTE_TTL"] = ast.literal_eval(ttl.value)
            need(ns["QUOTE_TTL"] == 60)
        exec(compile(ast.Module(body=functions, type_ignores=[]), "<pure definitions>", "exec"), ns)
    pipeline = read(PIPELINE)
    need('"evidence_hash": fingerprint(asdict(token))' in pipeline and
         '"plan": asdict(plan), "evidence": asdict(token)' in pipeline)
    doc = json.loads(read(MARKET))
    need(doc["fictional"] is True and doc["credit_added"] == doc["verified_trades"] == 0
         and doc["live_authority"] is False and doc["checks"] == len(doc["cases"]) == 18)
    mapping = {r["case"]: r["diagnostic"] for r in doc["cases"]}
    need(mapping["covered_summary"] == mapping["independent_reference"] == "unconfirmed")
    need(mapping["expired_at_review"] == "time_invalid" and mapping["other_amount"] == "wrong_size")

    row = dict(quote_status="verified", quote_full=True, pair="fabricated pool",
               mint="fabricated asset", quote_pool="fabricated pool",
               quote_mint_in_scope="fabricated asset", quote_at=940, exit_quote_at=952,
               entry_quote_raw=500000, tokens_quote_raw=20, return_quote_raw=485000,
               impact_pct=0.1, quote_usdc_price=1.0)

    def accepts(amount=0.5, **edits):
        return not ns["quote_problem"](SimpleNamespace(**(row | edits)), SimpleNamespace(amount=amount), 1000)

    need(accepts() and accepts(quote_at=1000, exit_quote_at=1000))
    for changes in (dict(quote_at=939.999), dict(exit_quote_at=952.001),
                    dict(exit_quote_at=939.999), dict(exit_quote_at=1000.001),
                    dict(quote_pool="other"), dict(quote_mint_in_scope="other"),
                    dict(entry_quote_raw=499999), dict(entry_quote_raw=500001),
                    dict(amount=0.5000001), dict(tokens_quote_raw=True),
                    dict(return_quote_raw=0), dict(quote_full=1)):
        need(not accepts(**changes))
    # Scope limit. Positive quantities can be valid in isolation yet not be
    # the quantities of the independently expected appointment.
    need(accepts(tokens_quote_raw=21) and accepts(return_quote_raw=485001))
    need(accepts(amount=0.82, entry_quote_raw=820000))
    return dict(boundary_controls=2, malformed_rejected=12,
                coherent_but_unbound=3, reference_cases=len(mapping),
                synthetic=True, confirmed_legs=0, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
