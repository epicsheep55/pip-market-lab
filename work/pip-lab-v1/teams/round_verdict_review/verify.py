"""PIP-128. Check published later-period paper trades and fee reconciliation only."""
import csv
from datetime import datetime, timezone
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
RUN = LAB / "run01"
FEES = LAB / "teams/raceaudit/fees"
PINS = {
    "run_receipt": "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e",
    "fee_receipt": "ad8c409149af9002afebfb85cfaa695f459f558d1ec95166b96e51ff10573608",
    "protocol": "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0",
    "study": "f6053004baa8c6c1a861e03f9a6675b68eb0cef5ab1e94c77405751d6582e176",
    "reconciliation": "0eeaedfc3c4612183e4f57ec056fd180719e4a892f9ca998a42364d105e2679d",
}
COST = {"lower": (10, 310), "standard": (20, 3100), "stress": (50, 6200)}
PERIOD = {"majors": ["2026-02", "2026-08"], "solana": ["2026-06", "2026-12"]}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def read(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "input digest changed")
    return raw


def sources():
    receipt = json.loads(read(RUN/"receipt.json", PINS["run_receipt"]))
    links = json.loads(read(FEES/"receipt.json", PINS["fee_receipt"]))
    require(receipt["plan"] == links["protocol_sha256"] == PINS["protocol"] and
            receipt["digest"] == links["outcomes_sha256"] and links["reconciliation_sha256"] == PINS["reconciliation"],
            "wrong run linkage")
    plan = json.loads(read(LAB/"protocol.json", PINS["protocol"]))["data"]
    require(plan["spec"] == PINS["study"] and plan["start"] == 8000000, "wrong plan")
    read(LAB/"Study.md", PINS["study"])
    require({k: (bp, fix) for k, bp, fix in plan["scenarios"]} == COST and
            {k: v[-2:] for k, v in plan["periods"].items()} == PERIOD, "period or costs")
    refs = {r["worker"]: r["sha"] for r in receipt["records"]}
    require(len(receipt["records"]) == 12 and set(refs) == set(range(1, 13)), "arm coverage")
    cases = {}
    for i, h in refs.items():
        arm = json.loads(read(RUN/f"arm-{i:02d}.json", h), parse_float=F)
        require(arm["arm"] == i and arm["plan"] == PINS["protocol"] and set(arm["books"]) == set(PERIOD),
                "arm or baskets")
        for basket, book in arm["books"].items():
            require(book["id"] == i and book["label"] == plan["arms"][i-1] and
                    book["duration"] == plan["hours"][i-1], "rule metadata")
            for case in book["outcomes"]:
                if case["phase"] != "later":
                    continue
                key = (basket, i, case["scenario"])
                require(key not in cases and case["group"] == basket and case["id"] == i and
                        [case["start"],case["end"]] == PERIOD[basket], "duplicate or wrong window")
                cases[key] = case
    require(set(cases) == {(b, i, s) for b in PERIOD for i in refs for s in COST}, "expected 72 projections")
    tab = list(csv.DictReader(StringIO(read(FEES/"reconciliation.csv", PINS["reconciliation"]).decode("utf8"))))
    detail = {r["case"]: r for r in tab if "-later-" in r["case"]}
    require(len(tab) == len({r["case"] for r in tab}) == 216 and len(detail) == len(cases), "CSV keys")
    return cases, detail, refs


def clock(text):
    return int(datetime.strptime(text, "%Y-%m").replace(tzinfo=timezone.utc).timestamp())


def evaluate(case, audit):
    n, trades, fee = case["n"], case["trades"], case["fee"]
    require(n == len(trades) == int(audit["n"]) and n > 0, "closed line count")
    require(COST[case["scenario"]] == (case["bps"], fee), "fee parameters")
    require(case["hold_sol"] == int(audit["hold_sol"]), "baseline")
    start, end = map(clock, (case["start"], case["end"]))
    settled, gross, costs, prior = 8000000, 0, 0, start
    low_g = high_g = low_n = high_n = 0
    factor = F(10000-case["bps"], 10000)**2
    tolerance = F(1, 10**12)  # Sensitivity band around the displayed ratios, not a source-price reconstruction.
    for decision, _, enter, exit_at, _, size, rate, pnl, cash in trades:
        require(start <= decision and prior <= enter == decision+3600 < exit_at < end, "time order")
        require(420000 <= size == min(620000, ((settled//10-2*fee)//10000)*10000), "sizing")
        require(rate > 0 and size*rate*factor//1 - size - 2*fee == pnl, "displayed proceeds")
        settled += pnl
        require(settled == cash, "settled ledger")
        move = size*rate//1 - size
        gross += move
        costs += move-pnl
        low_g += size*(rate-tolerance)//1 - size
        high_g += size*(rate+tolerance)//1 - size
        low_n += size*(rate-tolerance)*factor//1 - size - 2*fee
        high_n += size*(rate+tolerance)*factor//1 - size - 2*fee
        prior = exit_at
    require((min(x[5] for x in trades), max(x[5] for x in trades), sum(x[5] < 620000 for x in trades)) ==
            tuple(int(audit[k]) for k in ("min_ticket", "max_ticket", "below_max")), "ticket audit")
    booked = settled-8000000
    require(booked == case["closed_net"] == int(audit["reported_closed"]) and
            booked == gross-costs and costs == case["cost_total"] == int(audit["total_cost_stored"]), "booked totals")
    require(case["without_best"] == booked-max(x[7] for x in trades), "best trade omitted")
    unresolved = case["unresolved"] is not None
    require(str(unresolved) == audit["unresolved"] and
            (case["net"] is None if unresolved else case["net"] == booked) and
            (audit["reported_final"] == "" if unresolved else int(audit["reported_final"]) == booked),
            "missing outcome handling")
    exact, fixed, variable, cost, net = (int(audit[k]) for k in
        ("exact_gross", "fixed_round_trips", "variable_and_floor", "total_cost_exact", "exact_closed"))
    require(fixed == 2*fee*n and variable >= 0 and cost == fixed + variable and net == exact-cost, "cost bridge")
    require(low_g <= exact <= high_g and low_n <= net <= high_n and
            max(abs(gross-exact), abs(costs-cost), abs(booked-net)) <= 1, "precision")
    require(low_g*high_g > 0 and low_n*high_n > 0, "sign ambiguity")
    label = ("unresolved" if unresolved else "positive" if booked > 0 else
             "negative_before_costs" if exact < 0 else "positive_before_costs_only")
    return dict(label=label, closed=n, gross=exact, fixed=fixed, variable_and_floor=variable,
                charges=cost, reconciled_closed=net, reported_closed=booked, final=case["net"],
                gross_delta=exact-gross, cost_delta=cost-costs, net_delta=net-booked)


def verify():
    cases, detail, refs = sources()
    projections, resized, standout, precision = {}, [], {}, {}
    for (basket, i, tier), case in cases.items():
        name = f"{basket}-{i:02d}-later-{tier}"
        x = evaluate(case, detail[name])
        projections[basket, i, tier] = x
        deltas = {key: x[key] for key in ("gross_delta", "cost_delta", "net_delta") if x[key]}
        if deltas:
            precision[name] = deltas
        if (basket, i) == ("majors", 10):
            standout[tier] = {k: x[k] for k in ("closed", "gross", "fixed", "variable_and_floor", "charges", "final")}
            standout[tier].update(without_best=case["without_best"], hold_sol=case["hold_sol"])
    for basket in PERIOD:
        for i in range(1,13):
            seq = [cases[basket,i,t]["trades"] for t in COST]
            require(len({tuple((*r[:5], r[6]) for r in rows) for rows in seq}) == 1, "different simulated selections")
            tickets = [tuple(r[5] for r in rows) for rows in seq]
            require(tickets[0] == tickets[1] and all(a >= b for a,b in zip(tickets[0], tickets[2])), "ticket order")
            if tickets[0] != tickets[2]:
                resized.append(f"{basket}-{i:02d}")
            require(len({projections[basket,i,t]["final"] is None for t in COST}) == 1, "coverage mismatch")
    summary = {}
    for tier in COST:
        selected = {f"{b}-{i:02d}": x for (b,i,t), x in projections.items() if t == tier}
        results = {k:[name for name,x in sorted(selected.items()) if x["label"] == k] for k in (
            "positive", "negative_before_costs", "positive_before_costs_only", "unresolved")}
        finished = [v for v in selected.values() if v["final"] is not None]
        counts = {k:len(v) for k,v in results.items()}
        counts.update(completed=len(finished), losses=sum(x["final"]<0 for x in finished),
                      reversed_by_fixed_alone=sum(0 < x["gross"] < x["fixed"] for x in finished),
                      closed_100_or_more=sum(x["closed"]>=100 for x in finished),
                      wins_100_or_more=sum(x["closed"]>=100 and x["final"]>0 for x in finished))
        require(sum(map(len, results.values())) == 24 and counts["losses"] ==
                counts["negative_before_costs"] + counts["positive_before_costs_only"], "status partition")
        summary[tier] = dict(counts=counts, categories=results,
                             positive_closed_but_missing=[name for name in results["unresolved"]
                                if selected[name]["reported_closed"] > 0])
    return dict(input_sha256=PINS, arm_sha256=refs, verifier_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                units="integer microdollars", periods_exclusive_end=PERIOD, projections=len(projections),
                closed_line_checks_including_repeated_cases=sum(v["closed"] for v in projections.values()),
                reviewed_settings=24, same_closed_selections=24, smaller_tickets_under_stress=resized,
                summary=summary, major_market_long_hold=standout, rounding_reconciled_minus_reported=precision,
                sign_ambiguous_within_one_trillionth_of_stored_ratio=0,
                scope="Published ledgers and fee reconciliation only. No fresh prices, independent fills or real trades.")


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, sort_keys=True))
