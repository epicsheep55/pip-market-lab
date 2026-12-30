"""Run or verify PIP-32. Requires only the adjacent read-only paper order arithmetic."""
import argparse
from dataclasses import asdict
import csv
import hashlib
from io import StringIO
from itertools import product
import json
from math import prod

from model import (Case, ROOT, U, PRICE, PLAN, ORDER_HASH, STARTS, SHARES, SHOCKS,
                   PATHS, COSTS, MODES, GATES, MINIMUM, admission, boundary, run, require)

CONTROLS = "9714cc788ccbccc755fe1cde196ce875d86cea1b75efa9a8dec5f4db4813d3ca"
MODEL = "553b8b91f54cee8a5e07ce1c1d6e91eba76a14fb748c1f60d35de493ecc5f6b5"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    inputs = {"Protocol.md":PLAN, "Controls.md":CONTROLS, "model.py":MODEL,
              "../core/ledger.py":ORDER_HASH}
    for name, identity in inputs.items():
        require(digest(ROOT/name) == identity, name + " differs from freeze")
    # The owner plan can evolve. Record the reference at design time, without
    # depending on later workspace edits or reading account records.
    return inputs | {
        "study.py":digest(ROOT/"study.py"),
        "../../../../PLAN.md":"381d47012af699c8e93321f5fc102f2a212a5e3285e84c00491c49ceebfc910f",
        "../income/README.md":"41c2a006bfe35e931e1d1545a65cb7705effadb3d653bf1e0a992f8851490fb5",
        "../ratchet/README.md":"4990f12cd1245695f46b51a0d22208b4f68382c08dd5b600ac410b17ee7fe8d7"}


def passive(row, trace):
    base = row["milestone"] - row["initial_growth"]
    cost = COSTS[row["costs"]]
    result = dict(passive_state="not_applicable", passive_cash=None, passive_open_mark=None)
    if row["mode"] != "no_draw" or row["order_cap"] != "relaxed" or not row["risk_basis"]:
        return result
    lot = admission(row["risk_basis"], cost)
    if not lot:
        return dict(passive_state="below_minimum", passive_cash=base, passive_open_mark=0)
    final_px = PRICE * prod(100+e["change_pct"] for e in trace) // 100**len(trace)
    if lot.gross(final_px) < MINIMUM:
        return dict(passive_state="unresolved", passive_cash=base-lot.debit,
                    passive_open_mark=lot.mark(final_px,cost))
    return dict(passive_state="closed", passive_cash=base-lot.debit+lot.mark(final_px,cost),
                passive_open_mark=0)


def omit_best(case, trace):
    best = max(trace, key=lambda e:e["realized_change"])
    if best["realized_change"] <= 0:
        return dict(best_omitted=None, deletion_cash=None, deletion_mark=None, deletion_seeds=None,
                    deletion_status=None)
    revised, _ = run(case, omit=best["step"])
    return dict(best_omitted=best["step"], deletion_cash=revised["ending_cash"],
                deletion_mark=revised["unsettled_mark"], deletion_seeds=revised["conditional_seeds"],
                deletion_status=revised["status"])


def cash(x):
    prefix = "-" if x < 0 else ""
    return prefix+str(abs(x)//U)+"."+f"{abs(x)%U:06d}"


def table(items):
    plain = {"step","day","change_pct","units_e8","last_failure_day","floor_pct",
             "shock_pct","conditional_seeds","actual_approved","market_sales","blocked_buys",
             "best_omitted","deletion_seeds"}
    text = StringIO()
    writer = csv.DictWriter(text, fieldnames=items[0].keys(), lineterminator="\n")
    writer.writeheader()
    for row in items:
        writer.writerow({k:cash(v) if type(v) is int and k not in plain else v
                         for k,v in row.items()})
    return text.getvalue().encode()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",",":"), allow_nan=False)+"\n").encode()


def compute():
    identities = sources()
    rows, traces, examples, boundaries, custody = [], {}, [], [], []
    for values in product(STARTS,SHARES,SHOCKS,PATHS,COSTS,MODES,GATES):
        case = Case(*values)
        row, trace = run(case)
        row.update(passive(row,trace))
        row.update(omit_best(case,trace))
        row["all_cash_control"] = row["milestone"]-row["initial_growth"]
        rows.append(row)
        traces[case.key] = trace
        if case.gate == "original":
            require(not row["conditional_seeds"] and not row["market_sales"], "cap violated")
        if case.mode == "repeat" and case.gate == "relaxed" and case.cost == "base" and (
            (case.dollars==100 and case.share==80 and case.path=="gain" and case.shock==-50)
            or (case.dollars==1000 and case.share==80 and case.path=="gain" and case.shock in (0,-50))
            or (case.dollars==1000 and case.share==90 and case.path=="late" and case.shock==0)):
            examples.extend(dict(case=case.key,**item) for item in trace)
    require(len(rows)==len(traces)==768, "grid coverage")
    for dollars in STARTS:
        for name,cost in COSTS.items():
            boundaries.extend(dict(cost=name,**r) for r in boundary(dollars*U,cost))
        for share in SHARES:
            floor = next(r["initial_floor"] for r in rows if r["milestone"]==dollars*U
                         and r["floor_pct"]==share)
            custody.append(dict(milestone=dollars*U,floor_pct=share,initial_floor=floor,
                                nominal_after_5pct_haircut=floor*95//100,
                                below_commitment=floor-(floor*95//100),
                                accessible_during_total_outage=0, eventual_recovery=None))
    proof = dict(question="PIP-32", types="synthetic accounting only",
                 lead="/root/core_lab_lead", reviewer="/root/core_lab_lead/floor_reviewer",
                 unique_market_observations=0, independently_confirmed_trades=0,
                 qualified_restarts=0, synthetic_sequences=len(SHOCKS)*len(PATHS),
                 units="money micro-USDT, quantities scaled 1e8, price changes in percent",
                 sources_at_design=identities, settings={k:asdict(v) for k,v in COSTS.items()},
                 moves=PATHS, thresholds=boundaries, custody_stress=custody, cases=rows, events=traces)
    outputs = {"proof.json":encode(proof), "cases.csv":table(rows),
               "boundaries.csv":table(boundaries), "events.csv":table(examples),
               "custody.csv":table(custody)}
    manifest = {"experiment":"PIP-32", "sha256":{
        k:hashlib.sha256(raw).hexdigest() for k,raw in outputs.items()}}
    return outputs | {"receipt.json":encode(manifest)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    verify = parser.parse_args().check
    for name, raw in compute().items():
        if verify:
            require((ROOT/name).read_bytes()==raw, name+" mismatch")
        else:
            (ROOT/name).write_bytes(raw)
        print("PASS",name,len(raw))

