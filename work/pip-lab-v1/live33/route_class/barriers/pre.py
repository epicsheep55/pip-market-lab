"""PIP-332. Exact public labels before reader dispatch, trial02 only."""

import __future__
import ast
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS


ROOT = Path(__file__).resolve().parents[2]
TRIAL = ROOT / "operator/trial02"
REPLAY = ROOT / "routing/next/barriers/labels_v3.py"
PINS = {
    "core/pipeline.py": "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "core/evidence_status.py": "db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9",
    "core/quote_monitor.py": "d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b",
    "agents/market.py": "96f07dc35d0ac97749c7a732a4010063c40a6f955b38be7c7cbc7ff9d33c87a3",
    "core/opportunities.py": "329f5691d1b8a37df569159b10a942caca8b9a36b1f7e029254c50f86dbbc622",
    "tests/test_chart_budget_next.py": "6a0c510fca348a62629feea8aff9e2cd587247647a863ac744841f073fa94b8e",
}
LINES = dict(safety=497, sale=499, account=501, chart=289, fixed=505, deferred=506,
             preparation=538, bypass=866)
AMBIGUITY = {
    "safety": "Risk issue or failed migration. No particular failed report is identified.",
    "sale": "Missing, stale or invalid independent sale or flow evidence.",
    "account": "Halted, stale or at least three positions. No specific cause is shown.",
    "chart": "Required chart check failed. Several price inputs share this label.",
    "fixed": "The named three gaps suffice. Other checks may also fail.",
    "deferred": "Vote ceiling below ten. The exact combination is unknown.",
    "preparation": "Exception before the reader started. No failing substep is identified.",
    "bypass": "No public reader and a missing pair. Published status only.",
}


def require(test, detail):
    if not test:
        raise AssertionError(detail)


def check():
    source = {name: (TRIAL / name).read_bytes() for name in PINS}
    for name, data in source.items():
        require(sha256(data).hexdigest() == PINS[name], name)
    require(sha256(REPLAY.read_bytes()).hexdigest() ==
            "c6b05999a6f055238d7376f21b7c4f1c50ec5dbc4b116e10c73eba9e3e828948", "replay")
    inert = run_path(str(REPLAY))
    tree = ast.parse(source["core/pipeline.py"])
    labels = {n.lineno: n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
              and type(n.value) is str and n.value.startswith(("Quote skipped ", "Quote deferred "))}
    require(set(labels) == set(LINES.values()), "Unclassified pre-reader label")
    labels = {kind: labels[line] for kind, line in LINES.items()}
    for kind, text in labels.items():
        raw, row, calls = inert["_row"](kind, False)
        require(calls == 0 and row["quote_status"] == text and not row["quote_coverage"], kind)
        require(inert["_summary"]([row])["skipped"] == 1, kind)
        require((raw["quote_status"] != text) == (kind == "bypass"), "overlay")

    # Use only the pure chart functions on synthetic inputs corresponding to
    # tests/test_chart_budget_next.py lines 24–47. No application imports.
    fns = [node for name in ("agents/market.py", "core/opportunities.py", "core/pipeline.py")
           for node in ast.parse(source[name]).body if isinstance(node, ast.FunctionDef)
           and node.name in ("entry_signal", "trigger", "chart_blocks_entry", "market_session")]
    env = dict(number=inert["number"], ENTRY_READY="Entry trigger met",
               MARKET="market", REQUIRED={"SNIPER_EXEC"})
    exec(compile(ast.Module(fns, []), "<inert chart>", "exec",
                 flags=__future__.annotations.compiler_flag), env)
    book = dict(entry_strategy="market", mode="live", connected=True, authorized=True,
                funded=True, armed=True, pending=False, positions=[])
    examples = {"change_26": dict(change_5m=26), "no_closes": dict(closes=()),
                "below_average": dict(closes=(1., 1.15, 1.17)),
                "outside_support": dict(closes=(.5, .51, .52)), "recovered": {}}
    chart = {}
    for kind, changes in examples.items():
        token = NS(**(dict(source="live", migration_verified=True, price=1.04,
                          closes=(1., 1.01, 1.02), change_5m=4) | changes))
        chart[kind] = env["trigger"](token)
        require(env["chart_blocks_entry"](token, book) == (kind != "recovered"), kind)
        require(not env["chart_blocks_entry"](token, book | {"reference_only": True}), kind)
    return dict(labels=labels, lines=LINES.copy(), ambiguity=AMBIGUITY.copy(), chart_cases=chart)
