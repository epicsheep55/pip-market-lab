"""Synthetic restart handoffs through sealed reader functions, without app imports."""
from __future__ import annotations

import ast
from copy import deepcopy
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "critic/next"
S = runpy.run_path(str(BASE / "stage.py"))
A, M, NOW = (S[key] for key in ("A", "M", "NOW"))
require = A["require"]


def reader():
    health = A["bounded"](BASE / "Consumer1.txt")
    monitor = A["bounded"](BASE / "Validator1.txt")
    require(A["sha256"](health).hexdigest() ==
            "884c5a65f35f194ef762d41f5e0d46850ca1688e39bb451aeae2cdc9137d0dbb", "reader changed")
    require(A["sha256"](monitor).hexdigest() ==
            "d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b", "monitor changed")
    _, env = A["build"](monitor, health, M)
    # Supply only inert identifier/roster/tally answers. Keep every timing and
    # generation comparison from the consumer's ballot reader.
    fn = next(n for n in ast.parse(health).body if isinstance(n, ast.FunctionDef) and n.name == "ballots")
    require(ast.unparse(fn.body[1]) == "from data.market_checks import mint_address", "helper changed")
    del fn.body[1]
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(fn)), "unexpected import")
    env.update(ORIGINAL="synthetic", MARKET="other", mint_address=lambda v: v == "synthetic",
               tally=lambda votes: SimpleNamespace(yes=0, approved=False, vetoes=[], faults=[], votes=votes))
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "<ballot-age-filter>", "exec"), env)
    return env


def fixture():
    scan = M["scan"](True, at=NOW-22, quote_at=NOW-28, exit_quote_at=NOW-27,
                     mint="synthetic", votes=[dict(agent=name, vote="NO") for name in M["ROLES"]],
                     yes=0, approved=False)
    status = M["status"]([scan], at=NOW-21, quote_monitor=dict(
        cycle=8, at=NOW-21, skipped=0, requested=1, failed=0, complete=1, fresh_until=NOW+32))
    for worker in status["workers"].values():
        worker["last_at"] = NOW-23
    return dict(status=status, guardian=dict(pid=1, supervisor_pid=2, guardian_id="one",
                                             state="running", at=NOW),
                supervisor=dict(pid=2, guardian_pid=1, worker_pid=3, run_id="synthetic",
                                guardian_id="one", state="running", at=NOW))


def samples():
    yield "control", fixture(), "11111"
    for name, source, change in (
            ("old_scanner_same_pid", "status", dict(run_id="prior")),
            ("old_guardian_same_pid", "guardian", dict(guardian_id="prior")),
            ("wrong_parent", "supervisor", dict(guardian_pid=5)),
            ("wrong_supervisor", "guardian", dict(supervisor_pid=7)),
            ("wrong_scanner", "supervisor", dict(worker_pid=9)),
            ("old_guardian", "guardian", dict(at=NOW-10.1)),
            ("old_supervisor", "supervisor", dict(at=NOW-10.1)),
            ("future_supervisor", "supervisor", dict(at=NOW+2.1)),
            ("new_scanner_starting", "status", dict(phase="starting"))):
        r = fixture()
        r[source].update(change)
        yield name, r, "00000"
    r = fixture()
    r["guardian"]["at"] = NOW-10
    r["supervisor"]["at"] = NOW+2
    yield "boundary_pulses", r, "11111"
    r = fixture()
    r["status"].update(phase="scanning", scans=[], sources={}, workers={})
    del r["status"]["quote_monitor"]
    yield "fresh_generation_empty", r, "10000"
    for name, changes in (
            ("old_voter_heartbeat", dict(heartbeat=NOW-8.1)),
            ("voter_pid_collision", dict(pid=101, last_pid=101)),
            ("changed_pid_old_vote", dict(pid=500)),
            ("reused_pid_old_vote", dict(started_at=NOW-10)),
            ("new_voter_cleared", dict(pid=500, started_at=NOW-10, last_pid=None,
                                        last_vote=None, last_source="", last_at=0))):
        r = fixture()
        r["status"]["workers"]["role0"].update(changes)
        yield name, r, "11010"
    r = fixture()
    r["status"]["workers"]["role0"]["heartbeat"] = NOW-8
    yield "voter_pulse_boundary", r, "11111"
    for pid in (100, 500):
        r = fixture()
        row = r["status"]
        row.update(phase="scanning", reserved_cycle=9, scan_started_at=NOW-7)
        row["workers"]["role0"].update(pid=pid, started_at=NOW-10, last_pid=pid, last_at=NOW-3)
        yield ("reused" if pid == 100 else "new") + "_pid_first_return", deepcopy(r), "11110"
        row.update(phase="watching", cycle=9, at=NOW-1)
        row.pop("reserved_cycle")
        row["scans"][0].update(cycle=9, at=NOW-2, quote_at=NOW-6, exit_quote_at=NOW-5)
        row["quote_monitor"].update(cycle=9, at=NOW-1, fresh_until=NOW+54)
        for worker in row["workers"].values():
            worker["last_at"] = NOW-3
        yield ("reused" if pid == 100 else "new") + "_pid_completed", r, "11111"


def compute():
    env = reader()
    rows = {}
    for name, records, expected in samples():
        env["read"] = lambda path: records[path.name.removesuffix(".json")]
        health = env["health"](M["Virtual"](), now=NOW)
        ballot = env["ballots"](M["Virtual"](), now=NOW)
        status = records["status"]
        newest = max((r["started_at"] for r in status["workers"].values()), default=0)
        after_replacement = any(row["source"] == "live" and row["cycle"] == status["cycle"]
                                and newest <= row["at"] <= status["at"] for row in status["scans"])
        flags = [health[key] for key in ("connected", "recent_market_batch", "healthy", "jupiter_recent_quotes")]
        flags.append(ballot["current"])
        actual = "".join(str(int(flag)) for flag in flags)
        require(actual == expected, (name, actual, expected))
        rows[name] = dict(flags=actual, current_worker_ballots=health["workers_with_recent_ballots"],
                          generation_matched_health=bool(health["healthy"] and after_replacement))
    return rows


def verify():
    rows = compute()
    require(rows == json.loads((HERE / "Result.json").read_bytes()), "restart evidence drift")
    return len(rows)


if __name__ == "__main__":
    print(verify())
