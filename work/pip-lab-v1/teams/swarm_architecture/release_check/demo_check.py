"""Compare the public synthetic demo to the previously frozen independent rules."""
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

HOME = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME))
from check import BASE, receipt, version, write_once


def isolated(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.startfile"):
        raise AssertionError("unexpected external activity")


sys.addaudithook(isolated)
sys.path.insert(0, str(BASE / "independent"))
from seat_ref import decode, choose, explore, strict
from invented import snapshot
import demo

FILES = ["demo.py", "DemoPlan.md", "invented.py", "screen.py", "seat.py", "preview.py",
         "independent/seat_ref.py", "independent/oracle.py", "independent/benchmark.py",
         "independent/audit.py", "release_check/demo_check.py", "release_check/Plan.md",
         "release_check/check.py", "Bench.json"]


def expected(params):
    c = decode(snapshot(params["rows"], params["case"]), "demo", params["turn"])
    c = replace(c, capacity=params["capacity"])
    kind = params["condition"]
    if kind == "empty":
        c = replace(c, rows=())
    if kind == "denied":
        c = replace(c, providers={k: (v[0], v[1], True) for k, v in c.providers.items()})
    if kind == "expired":
        c = replace(c, rows=tuple((*r[:2], c.now - 61, *r[3:]) for r in c.rows))
    history = params["history"]
    if history == "repeat":
        ids = [r["asset"] for r in choose(c)["shortlist"]]
        c = replace(c, last={**c.last, **dict.fromkeys(ids, c.now - 301)})
    if history == "all":
        ids = {m[0] for m in c.catalog.values() if m[0]}
        c = replace(c, last={**dict.fromkeys(ids, c.now - 301), **c.last})
    out, status = explore(c, choose(c))
    strict(c, out)
    firsts = sum(r["asset"] not in c.last for r in out["shortlist"])
    repeat = len(out["shortlist"]) - firsts
    screen = dict(schema="pip.breadth.research.1", origin="invented", snapshot_at=c.now,
                  age_seconds=0, research_only=True, counts=out["counts"], rejects=out["rejects"],
                  providers_seen=len(c.providers),
                  providers_with_selection=sum(x > 0 for x in out["used"].values()))
    return dict(schema="pip.breadth.demo.1", research_only=True, origin="invented",
                case=params["case"], condition=kind, history=history, capacity=c.capacity,
                turn=c.turn, batches=len({r[0] for r in c.rows}), ticket_millionths=c.ticket,
                screen=screen, seat_status=status, first_time_nominations=firsts,
                repeat_nominations=repeat, network_requests=0, completed_market_reviews=0,
                submitted_orders=0)


def cases():
    for case in ("dense", "noisy", "large"):
        base = dict(rows=1000, case=case, condition="normal", history="initial", capacity=12, turn=0)
        yield base
        yield dict(base, history="repeat")
        yield dict(base, history="all")
        yield dict(base, history="repeat", capacity=1, turn=7)
        yield dict(base, capacity=1, turn=10**9)
        yield dict(base, capacity=0)
        for kind in ("empty", "denied", "expired"):
            yield dict(base, condition=kind)
        yield dict(base, rows=20000)


def negative():
    invalid = [dict(workers=x) for x in (False, 0, 2, 8)]
    invalid += [dict(capacity=x) for x in (True, -1, 13)]
    invalid += [dict(turn=x) for x in (True, -1, 10**9 + 1)]
    invalid += [dict(rows=42), dict(case="other"), dict(condition="online"), dict(history="none")]
    for values in invalid:
        try:
            demo.demo(**{"rows": 1000, **values})
        except ValueError:
            continue
        raise AssertionError(("invalid settings allowed", values))
    corrupt = [b'{', b'{}', b'[["A",1]]', b'[["B","P",1,2,3,4,5,6]]']
    batches, data = demo.prepare(1000, "dense", "normal", "initial", 12, (0,))
    for count in (1, 4):
        with demo.pool(count) as executor:
            for raw in corrupt:
                try:
                    demo.evaluate((*batches, ("A", raw)), data, 0, executor)
                except ValueError:
                    continue
                raise AssertionError("partial batch improperly accepted")
    return len(invalid), len(corrupt) * 2


def main():
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    assert sys.version_info[:2] == (3, 12)
    hashes = {n: version(n) for n in FILES}
    checks = []
    archive = {(r["rows"], r["case"]): r["first"] for r in receipt("Bench.json")["records"]}
    for params in cases():
        wanted = expected(params)
        if params["rows"] == 20000:
            assert wanted["screen"] == archive[20000, params["case"]]
        for workers in (1, 4):
            result = demo.demo(**params, workers=workers)
            assert result == dict(wanted, worker_limit=workers), (params, workers)
        checks.append(dict(**params, status=wanted["seat_status"], counts=wanted["screen"]["counts"],
                           firsts=wanted["first_time_nominations"], repeats=wanted["repeat_nominations"]))
    invalid, corrupt = negative()
    assert hashes == {n: version(n) for n in FILES}
    statuses = dict(Counter(c["status"] for c in checks))
    assert set(statuses) == {"empty", "fresh", "unavailable", "replaced"}
    summary = dict(sources=hashes, synthetic=True, cases=checks, status_per_case=statuses,
                   modes=[1, 4], full_comparisons=2 * len(checks),
                   invalid_settings_refused=invalid, interrupted_batches_refused=corrupt)
    print(write_once(HOME / "Demo.json", summary))
    print("Matched", len(checks) * 2, "results.", statuses)
    print("Refused", invalid, "invalid settings and", corrupt, "malformed batches")


if __name__ == "__main__":
    main()
