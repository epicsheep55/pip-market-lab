"""Check sealed summaries and the released calendar. No bar files or simulation."""
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[4]
LEAD = "live33/fixed/ideas/baselines/lead/Results.json"
TAPE = "921b629edee13fe4470fef5da626c59c1edeb6e68a381caa6aa48fb9f216a953"


def check():
    pins = {}

    def read(name, digest=None):
        blob = (LAB / name).read_bytes()
        pins[name] = sha256(blob).hexdigest()
        if digest and pins[name] != digest:
            raise ValueError("Changed evidence " + name)
        return blob.decode("utf8")

    def saved(name, digest=None):
        return json.loads(read(name, digest), parse_float=D)

    tape = saved("teams/tape/output/summary.json",
                 "2504eaf46c70a8db57ddf6fe16b3fd1a9b6db2884214b629c013d3d46d64af85")["symbols"]["SOLUSDC"]
    audit = saved("teams/tape/audit/report.json",
                  "d8ee67699ee1f54d72f53f409621ceb2996fdc2275ba90ec2a44df5d730da4cd")
    leg = audit["symbols"]["SOLUSDC"]
    capacity = saved("teams/sol_feasibility/Capacity.json",
                     "17b7becef13c4767221b9bb952c6140d0a0c048c4a830742879fbc577e21401c")
    assert audit["status"] == "passed"
    assert TAPE == tape["sha256"] == leg["sha256_gzip"] == capacity["sha256"]
    assert tape["first_hour"] == "2024-10-01T00:00:00Z" and tape["last_hour"] == "2026-12-24T23:00:00Z"
    span = datetime.fromisoformat(tape["last_hour"]) - datetime.fromisoformat(tape["first_hour"])
    assert span.total_seconds() // 3600 + 1 == tape["retained_hours"] == leg["hourly_rows_matched"] == 19560
    assert tape["rows_5m"] == leg["source_5m_rows"] == 19560 * 12
    assert tape["missing_5m"] == leg["retained_hours_with_idle_slots"] == 0
    first = capacity["first_opening_upper_bound_by_grid_hours"]["6"]["first_utc"]
    assert first == "2026-12-05T00:00:00+00:00"

    # Prior narrower control with the same reserve. Its terminal mark differs.
    agreement = saved("sol_case/Compared.json",
                      "74f0fae0536d48b30ae61c24a7a34881f016cb8de09c2e1783566943b4915475")
    assert agreement["unresolved"] == 0 and agreement["paths"] == 96
    primary = saved("sol_case/Outcomes.json", agreement["summary"][0])["results"]
    replay = saved("teams/sol_hour_replay/Summary.json", agreement["summary"][1])
    historic = {}
    for arm, charge in (("standard", 21000), ("stress", 50000)):
        key = "8000000/full/" + arm + "/passive"
        a, b = primary[key], replay[key]
        assert a["sales"] == b["sales"] == 1 and a["unresolved"] == 0
        assert a["initial_cash"] == b["cash_start"] == 6474900
        assert a["final_cash"] == b["cash"] == b["cash_start"] - 400000 + b["recovered"]
        assert a["held_lamports"] == b["gas"] == 10000000 - charge * 2
        assert a["untouched"] == b["untouched"] == 7086800
        assert a["marked"] == b["marked"] == a["untouched"] + a["over_holdings"]
        assert b["vs_untouched"] == a["over_holdings"]
        historic[arm] = {"terminal_micro": a["marked"], "vs_untouched_micro": a["over_holdings"]}

    # Only the existing 25 monthly decisions are used. No archive prices are opened.
    rows = saved(LEAD, "a87f26b6c10891ce4be4a278fd98cc7ffe3926acaa389adba3778b4eae65a442")["calendar"]
    assert len(rows) == 25
    ranked = []
    cash = D(primary["8000000/full/standard/passive"]["initial_cash"]) / 1000000
    for i, row in enumerate(rows):
        year, month = divmod(2024 * 12 + 10 + i, 12)
        assert row["decision"] == f"{year}-{month+1:02d}-01T00:00Z"
        when = datetime.fromisoformat(row["decision"])
        assert when.hour % 6 == 0 and when < datetime.fromisoformat(first)
        last = D(row["prior_close"])
        up = last > D(row["prior_open"])
        ceiling = min(D(".8"), (cash + D(".010") * last) / 10)
        required = D(".40") + D(".00505") * last
        gap = required - ceiling
        assert row["up"] is up and row["reserve_pass"] is False and gap > 0
        assert (ceiling, required, gap) == tuple(D(row[k]) for k in ("ceiling","required","shortfall"))
        ranked.append((gap, row["decision"], up, required, ceiling))

    def nearest(group):
        gap, when, up, required, ceiling = min(group)
        assert sum(r[0] == gap for r in group) == 1
        return dict(n=len(group), decision=when, positive=up, required_usd=str(required.normalize()),
                    ceiling_usd=str(ceiling.normalize()), shortfall_usd=str(gap.normalize()))

    all_rows, positive = nearest(ranked), nearest([r for r in ranked if r[2]])
    assert not all_rows["positive"] and positive["n"] == 10
    # Pin the nearest published designs without loading their market data.
    for source in ("teams/adaptive_cross/Plan.md", "teams/creative_patience/Plan.md",
                   "teams/later_growth/Plan.md", "teams/low_turnover/README.md",
                   "sol_case/Plan.md", "progress50/ideas/round15/Review.md",
                   "teams/vibe_cross/Plan.md", "teams/sol_feasibility/Scope.md"):
        read(source)
    return {"matched_tape_hash": TAPE, "verified_hours": tape["retained_hours"],
            "first_6h_reserve_boundary": first, "prior_passive_through_dec24": historic,
            "all_reviews": all_rows, "positive_only": positive, "eligible_starts": 0,
            "source_sha256": pins}


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE/"Check.json").read_bytes()):
        raise SystemExit("Evidence changed")
    print("PASS", result["all_reviews"], result["positive_only"])
