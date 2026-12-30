"""Verify actual candidate defaults, timeout notes, ballot serialization and retained timing."""
from __future__ import annotations
import ast
from dataclasses import asdict, dataclass, field, replace
import hashlib
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
REG = runpy.run_path(str(HERE.parent / "regression/check.py"))
BASE = REG["BASE"]
NOW, require = BASE["NOW"], BASE["require"]
REVISION = "19799233d57dd5198de0454b4f9bab27544c0b4469412d7ab3d245b877e2afb6"


def shape(root, text):
    ops, _ = BASE["load"](root, text)
    ops.update(replace=replace, __name__="__main__", dataclass=dataclass, field=field,
               _address=bool, _SYSTEM_PROGRAM="synthetic-system")
    def tree(path):
        return ast.parse(BASE["source"](root, path))
    def pure(nodes):
        part = ast.Module(body=nodes, type_ignores=[])
        require(not any(isinstance(x, (ast.Import, ast.ImportFrom)) for x in ast.walk(part)), "imports")
        return compile(part, "<isolated serialization>", "exec")
    def function(path, name):
        item, = [n for n in tree(path).body if getattr(n, "name", "") == name]
        return item
    classes = [n for n in tree("core/models.py").body if isinstance(n, ast.ClassDef)
               and n.name in ("Candidate", "Decision")]
    require(len(classes) == 2, "model definitions")
    exec(pure(classes), ops)
    for path, names in [("core/models.py", "VETOES"), ("core/voting_engine.py", "valid tally"),
                        ("data/creator.py", "_eligible _note _without_clearance")]:
        BASE["extract"](ops, BASE["source"](root, path), names)
    # Only the note assembly and the no-audit early return. Neither block reads data.
    creator = function("data/creator.py", "observe_launch")
    stop, = [i for i, n in enumerate(creator.body) if isinstance(n, ast.If)
             and ast.unparse(n.test) == "not _eligible(c)"]
    creator.body = creator.body[:stop+1]
    exec(pure([creator]), ops)
    lines = [n for n in function("data/evidence.py", "enrich").body
             if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in {"prior_notes", "output"}]
    require(len(lines) == 2, "note assembly")
    notes = pure(lines)
    async def enrich(client, candidate, report, *_):
        require(report is None, "risk failure required")
        local = dict(ops, candidate=candidate, creator="", tape={}, volume={}, history={}, social={},
                     tape_note="GeckoTerminal: synthetic", creator_note="Creator: incomplete history",
                     social_note="Social: synthetic")
        exec(notes, local)
        return await ops["observe_launch"](client, local["output"], {})
    ops["enrich"] = enrich
    return ops


def run(root, text):
    ops = shape(root, text)
    def outcome(at, suffix=None, macro_no=True):
        c = ops["Candidate"](mint="m0", pair="p0", symbol="TEST", price=1, observed_at=at-5,
                             age_minutes=90, dex_id="pumpswap", quote_mint="synthetic",
                             liquidity_usd=60_000, volume_5m=1800, volume_windows=3,
                             volume_median_5m=1400, buys_5m=16, sells_5m=9, change_5m=3)
        if suffix:
            async def fail(*_):
                return None, None, suffix
            reader = Box(client=object(), _fetch=fail, _risk_report=fail)
            c = BASE["finish"](ops["_inspect"](reader, c))
            require(c.notes[0] == "RugCheck: " + suffix and len(c.notes) == 5 and
                    c.dev_status == "creator identity or fresh contract report unavailable", "notes lost")
            require(ops["rug_issues"](c, at) and not ops["warning"](c), "timeout interpretation")
            c = replace(c, mint_check="verified", quote_status=BASE["FAIL"])
        else:
            c = replace(c, audit_at=at, mint_disabled=True, freeze_disabled=True, contract_safe=True,
                        largest_pct=5, top10_pct=20, lp_locked_pct=100, creator="synthetic")
            require(not ops["rug_issues"](c, at), "healthy control")
        yes = {"POSITION_SIZER"}
        if not suffix:
            yes.add("RUG_GUARD")
        if not macro_no:
            yes.add("MACRO_CHIEF")
        votes = [dict(agent=k, vote="YES" if k in yes else "NO", confidence=50, reason="fixture")
                 for k in reversed(ops["AGENTS"])]
        d = ops["tally"](votes)
        require(d.vetoes.count("RUG_GUARD") == int(bool(suffix)) and not d.faults, "veto type")
        return dict(roster=ops["ORIGINAL"], source="live", at=at, mint=c.mint, evidence=asdict(c),
                    votes=d.votes, yes=d.yes, vetoes=d.vetoes, faults=d.faults, approved=d.approved,
                    reference_only=True, event="skip", entered=False, quote_status=c.quote_status)

    def apply(h, row):
        ops["remember"](h, row, NOW)
        return h.get(("m0", "p0"))
    count = 0
    for tag in ("ConnectTimeout", "ReadTimeout", "TimeoutError"):
        failed = outcome(NOW-45, tag)
        require(failed["vetoes"] == ("RUG_GUARD", "MACRO_CHIEF"), "veto order")
        require(apply({}, outcome(NOW-45, tag, False)) is None, "single veto")
        for altered in (("MACRO_CHIEF", "RUG_GUARD"), ("RUG_GUARD",), ("RUG_GUARD", "RUG_GUARD")):
            require(apply({}, failed | {"vetoes": altered}) is not None, "inconsistent veto admitted")
        for outage in (failed, json.loads(json.dumps(failed))):
            require(apply({}, outage) is None, "timeout retained")
            history = {}
            prior = apply(history, outcome(NOW-75))
            require(prior and not prior.repeated and prior.reason == "three missing signals", "first rejection")
            require(apply(history, outage) is prior and prior.at == NOW-75, "prior clock reset")
            repeat = apply(history, outcome(NOW-15))
            require(repeat.repeated and repeat.flow_shortfall and repeat.at == NOW-15, "repeat lost")
            require(repeat.penalty(ops["sample"](0, surge=False), NOW) == 1, "real penalty lost")
            count += 1
    for age, expected in [(600, True), (601, False)]:
        history = {}
        first = outcome(NOW-15-age)
        ops["remember"](history, first, first["at"])
        apply(history, outcome(NOW-45, "ConnectTimeout"))
        last = apply(history, outcome(NOW-15))
        require(last.repeated is expected, "lookback renewed by timeout")
    return count


def check():
    raw = REG["CANDIDATE"].read_bytes()
    require(hashlib.sha256(raw).hexdigest() == REVISION, "revision changed")
    text = raw.decode("utf-8-sig")
    verified = {}
    for name in ("CURRENT", "STAGED"):
        root = BASE[name]
        REG["verify_candidate"](text, root=root)
        verified[name.lower()] = run(root, text)
    return {"verified_chains": verified, "lookback_bounds": [600, 601], "fresh_sales": 0}


if __name__ == "__main__":
    print(check())
