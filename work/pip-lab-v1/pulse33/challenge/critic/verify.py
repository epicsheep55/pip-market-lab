"""Recreate the sealed independent record and reconcile the primary result in memory."""
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
MASTER = HERE.parent
ORIGINAL = "3cce9c9ff86bdd3caff25a6ebd6772ae42770572293641c98c76bd7808cfff67"
PRIMARY = "80d0f22971a4c17472fad08638e8ae5a182c24da42808793c21f3ebfe21215f4"


def require(value, note):
    if not value:
        raise AssertionError(note)


def check(path, digest):
    value = path.read_bytes()
    require(sha256(value).hexdigest() == digest, path.name)
    return value


def key(row):
    return tuple(row[k] for k in ("start", "budget_usd", "cost", "policy"))


def expected(row):
    span = row["all"]
    output = {"start": row["start"], "budget_usd": row["budget_usd"], "policy": row["policy"],
              "cost": row["cost"], "terminal_usd": row["end_usd"], "core_usd": row["core_usd"],
              "outside_core_usd": row["free_usd"], "net_usd": span["net"], "months": span["months"],
              "fees_usd": row["fees_usd"], "monthly_net_usd": span["average"], "status": "modeled",
              "below_minimum": row["unmet"], "drawdown_pct": row["drawdown_pct"], "stop_month": row["stop_month"],
              "simulated_buys": row["simulated_buys"], "simulated_sales": row["simulated_sales"],
              "first12_net_usd": row["first12"]["net"], "later_monthly_net_usd": row["later"]["average"],
              "losing_months": span["losing"], "months_ge_4000": span["hits"], "end": "2026-06",
              "missing": 0, "withdrawals_usd": "0.00",
              "worst_month": span["worst_month"] if span["losing"] else None,
              "worst_net_usd": span["worst_change"] if span["losing"] else "0.00"}
    if row["policy"] == "Guard" and row["budget_usd"] == 40000:
        output["yearly"] = [{"start": y+"-01", "months": p["months"], "net_usd": p["net"]}
                            for y, p in row["years"].items()]
    return output


def independent():
    for name, digest in json.loads((HERE / "Initial.json").read_bytes()).items():
        check(HERE/name, digest)
    stored = json.loads(check(HERE / "Independent.json", ORIGINAL))
    audit = runpy.run_path(str(HERE / "replay.py"))
    raw = {}
    # Observe the rational terminal amount before formatting. Do not alter any decision.
    namespace = audit["account"].__globals__
    previous = namespace["settle"]
    def observe(start, cash, reserve, peak, policy):
        answer = previous(start, cash, reserve, peak, policy)
        raw[current] = cash
        return answer
    namespace["settle"] = observe
    try:
        tape = audit["archive"]()
        for row in stored["cases"]:
            current = key(row)
            require(audit["account"](tape, *current) == row, ("independent drift", current))
    finally:
        namespace["settle"] = previous
    require(len(raw) == len(stored["cases"]) == 48, "case count")
    return audit, stored, raw


def verify():
    audit, stored, raw = independent()
    lead_seals = json.loads((MASTER / "Freeze.json").read_bytes())
    check(MASTER / "simulate.py", lead_seals["simulation"])
    lead = runpy.run_path(str(MASTER / "simulate.py"))
    report = json.loads(check(MASTER / "Result.json", PRIMARY))
    release, paths = lead["build"]()
    require(release == report and report["orders"] == 0 and report["research_only"] is True, "release")
    rows = {key(r): r for r in report["cases"]}
    require(rows.keys() == raw.keys() == paths.keys() and len(report["cases"]) == 48, "membership")
    monthly, after_stop = 0, 0
    with localcontext() as ctx:
        ctx.prec = 80
        for r in stored["cases"]:
            k = key(r)
            require(rows[k] == expected(r), (k, "account summary", {f for f in rows[k] if rows[k][f] != expected(r).get(f)}))
            buys = sales = 0
            fees = D(0)
            terminal = None
            for actual, proof in zip(paths[k], r["ledger"], strict=True):
                buys += actual["buys"]
                sales += actual["sales"]
                fees += actual["fees"]
                values = [actual["month"]] + [format(n, ".2f") for n in
                    (actual["after_cost"], actual["core"], actual["growth_cash"], fees)] + [buys, sales]
                require(values == proof, (k, actual["month"], "ledger"))
                if terminal is not None:
                    require(values[1:] == terminal, "restart after stop")
                    after_stop += 1
                if actual["month"] == r["stop_month"]:
                    terminal = values[1:]
                monthly += 1
    contrasts = {}
    for proof in report["tests"]:
        cohort = (proof["start"], 40000, proof["cost"])
        guard = raw[cohort+("Guard",)]
        table = {s: audit["fmt"](guard-raw[cohort+(s,)]) for s in ("Monthly", "Lock", "Stop", "Hold", "Cash")}
        for label in ("Monthly", "Lock", "Stop", "Hold"):
            require(table[label] == proof[f"vs_{label.lower()}_usd"], "signed comparison")
        g, m = rows[cohort+("Guard",)], rows[cohort+("Monthly",)]
        require(D(g["drawdown_pct"]) < D(m["drawdown_pct"]) and proof["reduced_drawdown"] is True
                and D(table["Monthly"]) < 0 and proof["improved"] is False, "guard verdict")
        require(D(g["first12_net_usd"]) < 48000 and D(g["monthly_net_usd"]) < 4000
                and not proof["year_one_target"] and not proof["full_target"], "economic goal")
        contrasts["/".join((cohort[0], cohort[2]))] = table
    boundary = runpy.run_path(str(HERE / "boundary.py"))["verify"](lead["protect"], audit["settle"])
    require(len(contrasts) == 4 and monthly == 2592 and after_stop == 300, "chronology count")
    return {"independent_sha256": ORIGINAL, "account_summaries": len(rows), "monthly_rows": monthly,
            "settled_rows_after_stop": after_stop, "guard_minus_usd": contrasts, "boundary": boundary,
            "discrepancies": 0, "orders": 0, "research_only": True}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
