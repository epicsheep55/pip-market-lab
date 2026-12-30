"""Read-only diagnostics. Synthetic tallies are injected after evaluation, never executed."""
from __future__ import annotations
import ast
from dataclasses import field, replace
from hashlib import sha256
from pathlib import Path
import runpy
from textwrap import dedent
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
G = runpy.run_path(str(HERE / "guard_cases.py"))
need = G["need"]


def verify():
    p, e, token, plan = G["setup"]()
    v = G["load"]("recheck.py", "recheck_752438ca.txt", G["V2"])
    raw = (HERE / "RoutingSource.txt").read_bytes()
    need(sha256(raw).hexdigest() == "5b3c4563fd36bf465a78684fe07efec18a0cebe2f39150d280fa876aa5ffa4ee",
         "original excerpts changed")
    lines = {int(s[:3]): s[4:] for s in raw.decode().splitlines()[1:]}
    def block(a, b):
        return dedent("\n".join(lines[i] for i in range(a, b+1))) + "\n"

    e.update(field=field)
    for name, names, pin in [
        ("core/models", "Decision ROLE_NAMES AGENTS APPROVALS VETOES", p["PINS"]["core/models"]),
        ("agents/strength", "REQUIRED NAMES ORIGINAL MARKET qualified",
         "47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036"),
        ("core/voting_engine", "valid tally",
         "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470")]:
        data = (p["TRIAL"] / (name+".py")).read_bytes()
        need(sha256(data).hexdigest() == pin, name)
        chosen = [n for n in ast.parse(data).body if
                  (n.targets[0].id if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                   else getattr(n,"name",None)) in names.split()]
        need(len(chosen)==len(names.split()), "definitions "+name)
        exec(compile(ast.Module(chosen,[]), name, "exec"), e)
    exec(block(310,319),e)
    # Only the watching arm and skip outcome. No entry, review client or state functions.
    diagnostic = (block(851,854)+block(871,871)+block(875,877)[2:]+"else:\n    "+block(881,881)
                  +"scan = {\n"+block(888,892)+block(895,895)+"}\n"+block(926,927))
    # Pure public projection after row admission. Identity and liveness are out of scope.
    health = p["pinned"]("core/health").decode().splitlines()
    project = "for row in rows:\n" + "\n".join(health[189:208])

    def tally(no=(), faults=()):
        d = e["tally"]([dict(agent=a, vote="NO" if a in no else "YES", confidence=95, reason="fixture")
                        for a in e["AGENTS"]], faults)
        return replace(d, binding=(token,plan))

    outcomes = {}
    for label, at, valid in [("fresh",1003.,True), ("guard_failed",1003.,False), ("expired",1060.125,True)]:
        for yes, no in [(12,()), (10,("X_SENTIMENT","TG_SCANNER"))]:
            for suppress in (False, True):
                d = tally(no)
                need(d.yes==yes and d.approved, "synthetic input")
                if suppress:
                    d = replace(d,approved=False)
                ctx = dict(e, decision=d, token=token, plan=plan, tokens=[token], index=0, at=at,
                           time=SimpleNamespace(monotonic_ns=lambda:int(at*1e9)),
                           self=SimpleNamespace(watching=True, totals={"approved":0}),
                           ballot_book={"reference_only":True}, current={"armed":False}, preview=False,
                           reference_checks=[v["bind_pair"](lambda *a: valid, token)],
                           recheck=v["recheck"], roster=e["ORIGINAL"])
                exec(diagnostic,ctx)
                row = ctx["scan"]
                need(row["reference_only"] and row["entered"] is False and row["yes"]==yes, "watch only")
                need(ctx["tokens"][0] is ctx["token"] and row["quote_coverage"] == (label=="fresh"),
                     "synchronized reference")
                if label!="fresh":
                    need(G["clean"](ctx["token"]), "invalid pair retained")
                need(row["approved"] is (not suppress) and ctx["self"].totals["approved"]==int(not suppress)
                     and ctx["event"] == ("skip" if suppress else "approval"), "count and event")
                need(row["action"] == ("Required check · Fresh market evidence needed" if suppress
                                       else "Watch only, wallet not armed"), "action")
                for roster in (e["ORIGINAL"], e["MARKET"]):
                    out = dict(e, roster=roster, rows=[dict(row,mint="synthetic",roster=roster,
                                                         votes=list(row["votes"]))], reviews=[])
                    exec(project,out)
                    public, = out["reviews"]
                    need(public["approved"] is row["approved"] and public["quote_sample"] is row["quote_coverage"]
                         and "reference_only" not in public, "ballot projection")
                outcomes[f"{label}_{yes}_{'suppressed' if suppress else 'original'}"] = (
                    row["quote_coverage"], row["approved"], ctx["event"])
    for decision, text in [
        (tally(faults=("synthetic",)), "Worker fault: synthetic"),
        (tally(("RUG_GUARD",)), "Veto · Rug Filter"),
        (replace(tally(("SNIPER_EXEC",)),approved=False), "Required check · Sniper"),
        (tally(("TG_SCANNER","X_SENTIMENT","WHALE_TRACKER")), "Below quorum (9/12)")]:
        need(e["skipped"](decision)==text, text)
    return dict(diagnostics=len(outcomes), projections=2*len(outcomes), skipped_controls=4,
                expired_all_yes=outcomes["expired_12_original"], suppressed=outcomes["expired_12_suppressed"])


if __name__ == "__main__":
    print(verify())
