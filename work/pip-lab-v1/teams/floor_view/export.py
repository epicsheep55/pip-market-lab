"""Create a compact, lossless dashboard view of the frozen PIP-32 records."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from dictionary import CASE, EVENT, EXTRA, DICTIONARY, PLAIN

ROOT = Path(__file__).resolve().parent
STUDY = ROOT.parent / "floors"
RECEIPT = "2b87c81a3220c1c78b8a5fb501b0b942fb3db7c1b0b63ca2a8db1c0217fa0d4b"
SCHEMA = "pip-floor-view-1"
MICRO = 1_000_000


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))+"\n").encode()


def verify_text(cell, value, field):
    if value is None:
        ok = cell == ""
    elif type(value) is int and field not in PLAIN:
        ok = Decimal(cell)*MICRO == value
    else:
        ok = cell == str(value)
    need(ok, f"source discrepancy for {field}: {cell!r}, {value!r}")


def read_table(raw, columns, objects):
    reader = csv.DictReader(io.StringIO(raw.decode("utf8"), newline=""))
    need(reader.fieldnames == columns, "column order changed")
    count = 0
    for row, record in zip(reader, objects, strict=True):
        need(row.keys() == record.keys(), "source columns differ")
        for field, cell in row.items():
            verify_text(cell, record[field], field)
        count += 1
    return count


def load_sources():
    raw = (STUDY / "receipt.json").read_bytes()
    need(digest(raw) == RECEIPT, "PIP-32 receipt changed")
    hashes = json.loads(raw)["sha256"]
    data = {}
    for filename, expected in hashes.items():
        data[filename] = (STUDY / filename).read_bytes()
        need(digest(data[filename]) == expected, filename + " changed")
    doc = json.loads(data["proof.json"])
    for name, expected in doc["sources_at_design"].items():
        if name != "../../../../PLAN.md":
            need(digest((STUDY / name).read_bytes()) == expected, name + " changed")
    source_counts = {}
    for fn, label, columns in [
        ("cases.csv", "cases", list(CASE)),
        ("boundaries.csv", "thresholds", "cost test high core minimum_budget maximum_initial_floor shortfall_even_at_zero_floor minimum_seed free_needed".split()),
        ("custody.csv", "custody_stress", "milestone floor_pct initial_floor nominal_after_5pct_haircut below_commitment accessible_during_total_outage eventual_recovery".split()),
    ]:
        source_counts[fn] = read_table(data[fn], columns, doc[label])
    samples = list(csv.DictReader(io.StringIO(data["events.csv"].decode())))
    keys = [(r["case"], int(r["step"])) for r in samples]
    need(len(keys) == len(set(keys)), "duplicate event sample")
    selected = ({"case": k, **doc["events"][k][t]} for k, t in keys)
    source_counts["events.csv"] = read_table(data["events.csv"], ["case", *EVENT], selected)
    need(source_counts == {"cases.csv": 768, "boundaries.csv": 16, "custody.csv": 6, "events.csv": 28},
         "source row count")
    return doc, {**hashes, "receipt.json": RECEIPT}, source_counts


def compact_trace(c, trace):
    cid = c["case"]
    balance, floor, stake = c["milestone"], c["initial_floor"], c["initial_growth"]
    need(floor + stake + c["risk_basis"] == balance, cid + " opening")
    need(c["actual_approved"] == 0, cid + " approval data unavailable at event level")
    events = []
    attempts = sales = charges = net = lost = 0
    for t, e in enumerate(trace):
        need(e.keys() == EVENT.keys(), cid + " event fields")
        need((e["step"], e["before"], e["growth_lost"]) == (t, balance, stake), cid + " continuity")
        exposure = stake + e["debit"]
        during = balance - exposure
        need(during >= floor == e["locked"]-e["increased_lock"], cid + " entering floor")
        need(e["increased_lock"] >= 0, cid + " decreasing floor")
        sold = e["proceeds"] is not None
        unresolved = e["gross"] is not None and not sold
        need(unresolved == (e["gate"] == "sale_unresolved"), cid + " pending sale")
        need(e["cash_before_seed"] == during + (e["proceeds"] if sold else 0), cid + " cleared cash")
        reserve = e["conditional_seed"]
        closing = e["remaining_core_cash"]
        need(closing + reserve == e["cash_before_seed"], cid + " reservation")
        headroom = closing - e["locked"]
        need(headroom >= 0 and e["unused_core_above_basis"] == max(0, headroom - c["risk_basis"]),
             cid + " remaining basis")
        if reserve:
            need(e["gate"] == "fundable" and c["mode"] == "repeat" and t+1 < len(trace),
                 cid + " reservation eligibility")
        attempts += int(reserve > 0)
        sales += int(sold)
        charges += e["buy_fee"] + e["sell_fee"]
        net += e["realized_change"]
        lost += stake
        mark = closing + reserve + e["unpaid_mark"]
        pending = e["debit"] if unresolved else 0
        need(net == e["cumulative_income"] and c["milestone"]+net-lost-pending == closing+reserve,
             cid + " cash recovery")
        extra = dict(floor_before=floor, cash_during_investment=during, combined_exposure=exposure,
                     escrow_after=reserve, cash_above_floor=headroom, marked_total=mark,
                     open_debit=pending, conditional_count=attempts, approved_count=0)
        need(list(extra) == list(EXTRA), "derived field order")
        events.append([e[k] for k in EVENT] + list(extra.values()))
        balance, floor, stake = mark, e["locked"], reserve
    need(events and stake == 0, cid + " unfinished reservation")
    expected = dict(ending_floor=floor, ending_cash=closing, unsettled_mark=e["unpaid_mark"],
                    total_mark=balance, conditional_seeds=attempts, frozen=e["permanent_halt"],
                    market_sales=sales, realized_market_net=net, market_fees=charges,
                    final_gate=e["gate"], extra_growth_lost=lost-c["initial_growth"],
                    status=e["gate"] if e["gate"] in ("permanent_halt", "sale_unresolved") else "complete")
    need(all(c[k] == v for k, v in expected.items()), cid + " terminal state")
    return events

def counts(doc):
    cases = doc["cases"]
    events = [e for tr in doc["events"].values() for e in tr]
    result = dict(cases=len(cases), events=len(events), synthetic_sequences=doc["synthetic_sequences"],
                  conditional_attempts=sum(c["conditional_seeds"] for c in cases),
                  cases_with_attempts=sum(c["conditional_seeds"] > 0 for c in cases),
                  actual_approvals=sum(c["actual_approved"] for c in cases),
                  fundable_events=sum(e["gate"] == "fundable" for e in events),
                  unresolved=sum(c["status"] == "sale_unresolved" for c in cases),
                  frozen=sum(c["frozen"] for c in cases),
                  market_sales=sum(c["market_sales"] for c in cases),
                  statuses=dict(Counter(c["status"] for c in cases)),
                  gates=dict(Counter(e["gate"] for e in events)),
                  trace_lengths=dict(Counter(str(len(t)) for t in doc["events"].values())))
    need((result["cases"], result["events"], result["synthetic_sequences"], result["conditional_attempts"],
          result["cases_with_attempts"], result["actual_approvals"], result["fundable_events"],
          result["unresolved"], result["frozen"], result["market_sales"])
         == (768, 3840, 16, 94, 43, 0, 351, 16, 384, 1200), "population discrepancy")
    need(result["statuses"] == {"complete":384, "permanent_halt":368, "sale_unresolved":16}, "status counts")
    need(result["trace_lengths"] == {"1":384,"9":384}, "trace lengths")
    return result


def check_types(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            check_types(v)
    elif isinstance(obj, list):
        for v in obj:
            check_types(v)
    elif type(obj) is int:
        need(abs(obj) <= 2**53-1, "integer outside exact browser range")
    else:
        need(obj is None or type(obj) in (str, bool), "invalid scalar")


def build():
    doc, sources, sampled = load_sources()
    cases = doc["cases"]
    need(len(cases) == len(doc["events"]) and {c["case"] for c in cases} == set(doc["events"]),
         "case ID bijection")
    payload = dict(schema=SCHEMA, study=doc["question"], money_scale=MICRO, quantity_scale=100_000_000,
                   source_sha256=sources, source_csv_rows=sampled, totals=counts(doc),
                   dictionary=DICTIONARY, case_columns=list(CASE), event_columns=[*EVENT, *EXTRA],
                   cases=[[c[k] for k in CASE] for c in cases],
                   events=[compact_trace(c, doc["events"][c["case"]]) for c in cases])
    payload.update({k:v for k,v in doc.items() if k not in ("cases","events","question")})
    check_types(payload)
    body = encode(payload)
    need(b"</script" not in body.lower(), "unsafe script embedding")
    receipt = dict(schema=SCHEMA, filename="floors.json", bytes=len(body),
                   sha256=digest(body), source_sha256=sources, totals=payload["totals"])
    return {"floors.json":body, "receipt.json":encode(receipt)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare existing output byte for byte")
    args = parser.parse_args()
    for filename, raw in build().items():
        path = ROOT / filename
        if args.check:
            need(path.read_bytes() == raw, filename + " differs from the source projection")
        else:
            path.write_bytes(raw)
        print("PASS", filename, len(raw), digest(raw))


if __name__ == "__main__":
    main()
