"""Read-only probe of selected pure Python status transforms on synthetic sources."""
from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path
import re

BASE = Path(__file__).resolve().parent
STAGE = BASE.parents[1] / "operator" / "staged"


def selected(path, names, scope):
    """Load only named definitions. No application imports or startup code."""
    text = (STAGE / path).read_text(encoding="utf-8-sig")
    wanted = set(names.split())
    body = []
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            body.append(node)
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in wanted for t in node.targets
        ):
            body.append(node)
    exec(compile(ast.Module(body, type_ignores=[]), path, "exec"), scope)
    assert wanted <= scope.keys(), wanted - scope.keys()
    return text


def main():
    # Omit account, scan and worker content. Only the source and count projection
    # is tested here. No session or account state is supplied to these helpers.
    scope = {"math": math, "re": re, "MARKET": "synthetic_market", "ORIGINAL": "synthetic_original"}
    source = {}
    selected("core/evidence_status.py", "source_summary", source)
    selected("dashboard/health.py", "COVERAGE SUMMARY_SOURCES market_strategy display_source source_summary risk_profile", scope)
    server = selected("dashboard/server.py", "_STATUS _SOURCES _WORKER _public _status", scope)
    pipeline = (STAGE / "core/pipeline.py").read_text(encoding="utf-8-sig")
    fixtures = json.loads((BASE / "Fixtures.json").read_bytes())
    print("Source digests", *(hashlib.sha256(t.encode()).hexdigest()[:12] for t in (pipeline, server)))
    print("Monitor in pipeline and server", "quote_monitor" in pipeline, "quote_monitor" in server)
    for case in fixtures:
        if case["id"] not in {"operator_0226_counts", "mixed_outcomes", "completed_pair", "no_candidates"}:
            continue
        rows = [dict(r, migration_coverage=True, volume_coverage=True) for r in case["rows"]]
        source_label = source["source_summary"](rows, market=True)["Entry/exit"]
        sample = dict(case["status"])
        sample["sources"] = dict(sample["sources"], **{"Entry/exit": source_label})
        view = scope["_status"](sample)
        assert view["sources"]["Entry/exit"] == source_label
        assert view["sources"]["Jupiter"] == sample["sources"]["Jupiter"]
        assert view["sources"]["RugCheck"] == sample["sources"]["RugCheck"]
        assert view["risk_outage"] == sample["risk_outage"]
        assert view["cycle"] == sample["cycle"] and view["at"] == sample["at"]
        print(case["id"], source_label, "projected monitor", "quote_monitor" in view,
              "timeout detail", "RugCheck detail" in view["sources"])


if __name__ == "__main__":
    main()
