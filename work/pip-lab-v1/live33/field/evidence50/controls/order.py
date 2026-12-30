"""PIP-460. Review projection loss statically. Never import or run the collector."""
import ast
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
PROTOCOL = "live33/operator/Protocol.md"
FIRST = "live33/operator/First.json"
COLLECTOR = "live33/operator/observe.py"
MARKET = "live33/evidence50/Result.json"
SOURCES = {
    PROTOCOL: "61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb",
    FIRST: "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    COLLECTOR: "acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
    MARKET: "b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6",
}


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def read(name):
        raw = (ROOT / name).read_bytes()
        require(sha256(raw).hexdigest() == SOURCES[name], name)
        return raw.decode("utf-8")

    protocol, first = read(PROTOCOL), json.loads(read(FIRST))
    source, market = read(COLLECTOR), json.loads(read(MARKET))
    require("Retain the first result separately even if it lacks data." in protocol, "first frozen")
    require(market["score"][0] == [1, 4] and market["score"][3] == [0, 100], "prior score")
    require("Original order" in market["checks"][1]["condition"]
            and "Preserve earlier rejects" in market["checks"][1]["condition"]
            and "independent reviewer" in market["next_action"], "original discovery standard")
    require("unique ordered receipts" in market["checks"][2]["condition"]
            and "Reconcile this pair once" in market["checks"][3]["condition"], "later gates")

    counts = first["counts"]
    require(first["cycle"] == 17738 and counts["candidates"] == counts["reports"] == 3
            and counts["omissions"] == 0, "first population")
    require(counts["workers"] == 12 and first["vote_counts"] == [12, 12, 12]
            and first["vetoed"] == 3 and first["approved"] == 0, "ballots are not approvals")
    require(first["skipped"] == 3 and first["failed"] == counts["requested"] ==
            counts["complete"] == counts["fresh_until_ms"] == 0, "no reader checks")
    require(counts["risk_outage"] is False and counts["holds"] == 0, "other first holds")

    tree = ast.parse(source)
    collect = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                   and node.name == "collect")
    returns = [node.value for node in ast.walk(collect) if isinstance(node, ast.Return)]
    require(len(returns) == 1 and isinstance(returns[0], ast.Call)
            and ast.unparse(returns[0].func) == "dict", "single aggregate projection")
    fields = {kw.arg: ast.unparse(kw.value) for kw in returns[0].keywords}
    require(fields.get("row_counts") == "dict(result)" and fields.get("label_totals") == "dict(labels)",
            "counters projected instead of rows")
    require(not ({"rows", "candidates", "scans", "evidence_hash", "votes", "vetoes",
                  "observed_at", "migration_at", "receipts", "independent_review"}
                 & (set(fields) | set(first))), "no ordered review in either publication")
    require("result[\"preliminary\"]+=1" in source and "v.get('MIGRATION')=='YES'" in source
            and "('observed_at','migration_at')" in source, "local tests leave only a tally")

    # Permuting whole matched synthetic rows preserves every sum and maximum.
    # These scenarios are counterexamples, not reconstructions of the first receipt.
    a = ("reject", "eligible-A", "eligible-B")
    b = ("eligible-B", "reject", "eligible-A")
    require(sorted(a) == sorted(b) and a.index("reject") != b.index("reject"),
            "same aggregate permits a different rejection order")
    require(next(x for x in a if x != "reject") != next(x for x in b if x != "reject"),
            "first eligible example is not identified by the count")
    return {
        "checks": checks,
        "first_cycle": first["cycle"],
        "first_block": "no_checks",
        "decision": "The first receipt records three reports, three vetoed candidates and three skips. Neither a reader check nor a completed pair was recorded.",
        "disproof": "The collector checks candidate matches and source ages locally. Its published counts cannot identify the first qualifying market, preserve ordered rejects or authenticate an independent review.",
        "next_test": "Verify the original ordered decisions, earlier rejections and linked market evidence independently before considering any change to the score.",
        "limits": "First receipt and static projection only. No later cycle or original candidate data assessed.",
        "credit_added": 0,
    }
