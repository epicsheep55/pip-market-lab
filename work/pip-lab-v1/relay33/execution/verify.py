"""PIP-449. Single closed decision. No price generation or account replay."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
WHEN = "2025-10-08T18:00Z"
SOURCES = {
    "prior": ("progress50/evidence/round61/Ledger.csv", "66007574a25767cc27a509cd416f353adb11b30a5f1913a993cea7d01509dd3e"),
    "day": ("progress50/ideas/round47/Sales.csv", "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7"),
    "switch": ("relay128/ideas/Sales.csv", "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f"),
    "totals": ("relay128/ideas/Accounts.csv", "06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdfa98aa2175595a"),
}


def read(key):
    rel, expected = SOURCES[key]
    raw = (LAB / rel).read_bytes()
    assert sha256(raw).hexdigest() == expected, rel
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def account(r):
    return r["feed"], r["micro"]


def single(rows):
    selected = {account(r): (index, r) for index, r in enumerate(rows) if r["decision"] == WHEN}
    assert len(selected) == sum(r["decision"] == WHEN for r in rows) == 4
    assert set(selected) == {(v, m) for v in ("binance", "kucoin") for m in ("0", "200")}
    assert all(r["symbol"] == "ZEC" and r["window"] == "full" for _, r in selected.values())
    return selected


def check_event():
    # Only compare the existing cash flows at the specified decision.
    closed, prior, day = read("switch"), read("prior"), read("day")
    switched, before, fixed = map(single, (closed, prior, day))
    totals = {account(r): D(r["cash"]) for r in read("totals") if r["window"] == "full"}
    assert set(totals) == set(switched)
    rows = []
    for key, (i, r) in switched.items():
        prev = closed[i-1]
        assert i > 0 and prev["window"] == "full" and account(prev) == key and prev["exit"] < WHEN
        j, past = before[key]
        _, shorter = fixed[key]
        # Reject a superficial match if any of 16 common terms differs.
        assert len(r) == 17 and {k for k in r if r[k] != past[k]} == {"settled"}
        assert D(past["settled"]) != D(r["settled"]) and int(past["ledger_i"]) == j
        assert D(r["settled"]) - D(prev["settled"]) == D(r["net"]) == D(r["credit"]) - D(r["debit"])
        assert all(shorter[k] == r[k] for k in ("entry","buy","debit","units","cap"))
        assert shorter["exit"] == "2025-10-09T19:00Z" and shorter["reason"] == "time" and D(shorter["net"]) > 0
        assert r["entry"] == "2025-10-08T19:00Z" and r["cap"] == "0.62"
        rows.append(dict(feed=key[0], extra_micro_per_side=int(key[1]), prior_index=j, switched_index=i,
                         switch_net=r["net"], fixed_24h_net=shorter["net"],
                         switch_less_fixed=str(D(r["net"]) - D(shorter["net"]))))
    assert [r["prior_index"] for r in rows] == [56,57,58,59]
    assert [r["switched_index"] for r in rows] == [19,145,271,389]
    gaps = []
    for micro in ("0", "200"):
        k, b = ("kucoin", micro), ("binance", micro)
        gap = totals[k] - totals[b]
        booked = D(switched[k][1]["net"]) - D(switched[b][1]["net"])
        assert 0 < booked < gap
        gaps.append(dict(extra_micro_per_side=int(micro), event_gap=str(booked), closing_gap=str(gap),
                         fraction_percent=str((100*booked/gap).quantize(D("0.01")))))
    return dict(sales=rows, kucoin_less_binance=gaps, identical_nonbalance_fields=16,
                different_running_balances=4, fresh_sales=0)


def build():
    if not __debug__ or sys.version_info[:2] != (3,12) or not sys.dont_write_bytecode:
        raise RuntimeError("Use Python 3.12 -B -I -S")
    owners = json.loads((HERE / "Owners.json").read_bytes())
    paths = {"execution":"verify.py","stop_gap":"stop_gap/audit.py","critic":"critic/audit.py"}
    assert len(owners) == 3 and {o["id"]:o["file"] for o in owners} == paths
    assert len({o["task"] for o in owners}) == 3
    checks = {k: runpy.run_path(str(HERE / paths[k]))["check"]() for k in ("stop_gap","critic")}
    lead, specialist, critic = check_event(), checks["stop_gap"], checks["critic"]
    assert specialist["decision"] == critic["decision_utc"] == WHEN
    assert specialist["receipt_matches"] == critic["full_purchases"] == len(lead["sales"]) == 4
    assert specialist["planned_h"] == critic["selected_hours"] == 72
    assert specialist["before_window"] == 4 and not critic["restart_applicable"]
    assert specialist["missing"] == specialist["fresh_sales"] == critic["fresh_sale_credit"] == 0
    booked = {(r["feed"],r["micro"]): r for r in specialist["trace"] if r["status"] == "bought"}
    for r in lead["sales"]:
        event = booked[r["feed"], r["extra_micro_per_side"]]
        assert r["switch_net"] == event["net"] and event["entry"] == critic["entry_utc"]
        assert (event["exit"] == critic["split_utc"]) == (r["feed"] == "binance")
    return dict(task="PIP-449", decision=WHEN, lead=lead, **checks,
                fresh_sales=0, live_authority=False, contributors=3,
                proof_sha256={p:sha256((HERE/p).read_bytes()).hexdigest() for p in [*paths.values(),"Owners.json"]})


if __name__ == "__main__":
    actual = build()
    saved = json.loads((HERE / "Result.json").read_bytes())
    assert json.dumps(actual, sort_keys=True) == json.dumps(saved, sort_keys=True), "result mismatch"
    print(json.dumps(dict(task=actual["task"], matches=len(actual["lead"]["sales"]),
                          gaps=actual["lead"]["kucoin_less_binance"], fresh_sales=actual["fresh_sales"])))
