"""Reconcile the two one-purchase ledgers. No recommendation or price search."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from inputs import LAB, SPANS, SYMBOLS, CHARGES, controls, digest, load

getcontext().prec = 50
H = timedelta(hours=1)
MODES = ("hold", "stop")
GATES = [(p, c, s) for p in SPANS for c in CHARGES for s in SYMBOLS]
KEYS = [(*k, v) for k in GATES for v in MODES]
CAP = D(".62")
BUY = D("1.001")
SELL = D(".999")
STOP = D(".85")


def read_rows(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, strict=True))


def key(row):
    return row["period"], int(row["micro"]), row["symbol"]


def ledger(name):
    rows = read_rows(name)
    index = {(*key(r), r["mode"]): r for r in rows}
    assert len(rows) == 84 and set(index) == set(KEYS)
    return index


def price_bounds(rule, value, quantity):
    return (value > 0 and quantity >= rule["minimum"] and quantity <= rule["maximum"]
            and quantity % rule["step"] == 0 and value % rule["tick"] == 0
            and max(rule["quote_min"], rule["min_funds"]) <= value * quantity <= rule["quote_max"])


def check_gate(row, prefix, rule, rate):
    ref, buy, qty, principal, debit, stress = (
        D(row[prefix + "_" + k]) for k in ("ref", "buy", "units", "principal", "debit", "stress"))
    tick, step = rule["tick"], rule["step"]
    assert ref > 0 and buy - tick < ref * BUY <= buy and buy % tick == 0
    assert qty >= 0 and qty % step == 0 and qty * buy == principal
    assert debit == principal * BUY + rate and debit <= CAP < debit + step * buy * BUY
    assert stress % tick == 0 and stress <= buy * STOP * SELL < stress + tick
    allowed = (principal >= D(".42") and price_bounds(rule, buy, qty)
               and price_bounds(rule, stress, qty))
    assert int(row[prefix+"_ok"]) == int(allowed)
    return allowed


def verify_barriers(gates):
    raw = read_rows("critic/Gates.csv")
    independent = {(*key(row), row["gate"]): row for row in raw}
    assert len(independent) == len(raw) == 84
    for k in GATES:
        prior = gates[k]
        decision = datetime.fromisoformat(SPANS[k[0]][0] + "T00:00Z")
        for phase, time in (("prior", decision-H), ("entry", decision+H)):
            copy = independent[*k, phase]
            assert time == datetime.fromisoformat(copy["utc"])
            for field in ("units", "buy", "principal", "debit", "stress", "ok", "ref"):
                counterpart = "reference" if field == "ref" else field
                assert D(prior[phase+"_"+field]) == D(copy[counterpart]), (k, phase, field)
            assert sorted(prior[phase+"_failed"].split("|")) == sorted(copy["reasons"].split("|"))


def verify_exit_references(primary, limits):
    refs = read_rows("calculator/SaleReferences.csv")
    records = read_rows("critic/Exits.csv")
    close = {(*key(r), r["mode"]): D(r["sale_ref"]) for r in refs}
    details = {(*key(r), r["mode"]): r for r in records}
    assert len(close) == len(refs) and len(details) == len(records) == len(KEYS)
    assert set(close) == {k for k in KEYS if primary[k]["status"] == "closed"}
    for index, ref in close.items():
        row, proof = primary[index], details[index]
        assert not proof["issue"] and ref == D(proof["reference"])
        assert D(row["units"]) == D(proof["sale_units"])
        if index[-1] == "stop":
            assert D(proof["threshold"]) == D(row["buy"]) * STOP
        if row["reason"] == "stop":
            assert D(proof["trigger_low"]) <= D(proof["threshold"])
            assert ref == min(D(proof["threshold"]), D(proof["opening"]))
        else:
            assert ref == D(proof["opening"])
        assert D(row["sell"]) <= ref * SELL < D(row["sell"]) + limits[index[2]]["tick"]
    return details


def audit_path(path, other, gate, rule):
    period, micro, symbol = key(path)
    mode, status = path["mode"], path["status"]
    rate = D(micro) / 10**6
    for field in ("status", "prior_ok", "entry_ok"):
        assert path[field] == other[field], (key(path), mode, field)
    assert all(path[field] == gate[field] for field in ("prior_ok", "entry_ok"))
    assert status in ("unavailable", "closed", "unresolved")
    fits = path["prior_ok"] == path["entry_ok"] == "1"
    assert fits == (status != "unavailable")
    if not fits:
        for r in (path, other):
            assert not any(r[f] for f in ("cash", "net", "credit", "gross_sale"))
        return
    for field in ("units", "buy", "principal", "debit"):
        assert D(path[field]) == D(other[field]) == D(gate["entry_"+field])
    assert int(path["missing_marks"]) == int(other["missing_marks"])
    if status == "unresolved":
        assert not path["cash"] and not other["cash"]
        return
    assert not int(path["missing_marks"])
    for field in ("exit", "reason"):
        assert path[field] == other[field]
    for field in ("sell", "gross_sale", "credit", "net", "cash", "hours"):
        assert D(path[field]) == D(other[field]), (key(path), mode, field)
    start, end = [datetime.fromisoformat(v + "T00:00Z") for v in SPANS[period]]
    actual = datetime.fromisoformat(path["exit"])
    assert start + H <= actual < end and actual == start + H * (int(path["hours"]) + 1)
    assert (path["reason"] == "time" and actual == end-H) or (
        mode == "stop" and path["reason"] == "stop" and actual < end-H)
    qty, price, gross, credit, debit, net, cash = (
        D(path[field]) for field in ("units", "sell", "gross_sale", "credit", "debit", "net", "cash"))
    assert price_bounds(rule, price, qty)
    assert gross == qty * price and credit == gross * SELL - rate
    assert net == credit - debit and cash == 8 + net
    if path["reason"] == "stop":
        assert price <= D(path["buy"]) * STOP * SELL


def cash(record):
    return D(record["cash"]) if record["status"] == "closed" else None


def amounts(ledger, benchmarks, details, gates):
    output = []
    for p, charge, ticker, mode in KEYS:
        r = ledger[p, charge, ticker, mode]
        sol, combined = benchmarks[p, charge]
        assert sol == cash(ledger[p, charge, "SOL", "hold"])
        zec = cash(ledger[p, charge, "ZEC", mode])
        zec_hold = cash(ledger[p, charge, "ZEC", "hold"])
        result = cash(r)
        start = datetime.fromisoformat(SPANS[p][0] + "T00:00Z")
        out = dict(period=p, micro=charge, symbol=ticker, mode=mode, status=r["status"],
                   prior_ok=r["prior_ok"], entry_ok=r["entry_ok"],
                   decision=start.strftime("%Y-%m-%dT%H:%MZ"),
                   entry=(start+H).strftime("%Y-%m-%dT%H:%MZ") if r["status"] != "unavailable" else "")
        for k in "units buy principal debit exit reason sell gross_sale credit net cash hours missing_marks".split():
            out[k] = r[k]
        gate = gates[p, charge, ticker]
        for field in ("prior_ref", "prior_failed", "entry_ref", "entry_failed"):
            out[field] = gate[field]
        sale_proof = details[p, charge, ticker, mode]
        for field in ("threshold", "trigger_low", "opening", "reference", "sale_units", "issue"):
            out["exit_"+field if field in ("opening", "reference") else field] = sale_proof[field]
        for label, value in [("cash_control", D(8)), ("sol_hold", sol), ("combined", combined),
                             ("zec_hold", zec_hold), ("zec_same_mode", zec)]:
            out[label] = value
            out["minus_"+label] = result-value if value is not None and result is not None else None
        output.append(out)
    return output


def table(rows):
    stream = io.StringIO()
    wr = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
    wr.writeheader()
    wr.writerows(rows)
    return stream.getvalue().encode("ascii")


def keep(name, data):
    path = HERE / name
    if sys.argv[1:] == ["--record"]:
        with path.open("xb") as f:
            f.write(data)
    assert path.read_bytes() == data
    print(name, digest(path))


def run():
    references = controls()
    assert digest(HERE/"calculator/Freeze.json") == "bcfe42be7c5c758bb972f09980e87f32c39023d50db45baf3a31e31815907ec9"
    assert digest(HERE/"critic/Freeze.json") == "0c4885a1537524974155017a5d6bd8ec1c1936a33667d09648e9d9602f0fa280"
    for src in ("calculate.py", "test.py"):
        assert digest(HERE/"calculator"/src) == load(HERE/"calculator/Freeze.json")[src]
    assert digest(HERE/"critic/check.py") == load(HERE/"critic/Freeze.json")["script"]
    assert digest(HERE/"calculator/Results.csv") == digest(HERE/"critic/Results.csv")
    limits = {name: {k: D(v) for k, v in row.items()}
              for name, row in load(LAB/"teams/quantity_hold/Rules.json").items()}
    primary = ledger("calculator/Results.csv")
    reviewer = ledger("critic/Results.csv")
    checks = read_rows("calculator/Gates.csv")
    gate = {key(row): row for row in checks}
    assert len(checks) == len(gate) == 42 and set(gate) == set(GATES)
    verify_barriers(gate)
    details = verify_exit_references(primary, limits)
    for k in GATES:
        rule = limits[k[2]]
        for prefix in ("prior", "entry"):
            check_gate(gate[k], prefix, rule, D(k[1])/10**6)
        for mode in MODES:
            audit_path(primary[*k, mode], reviewer[*k, mode], gate[k], rule)
    comparison = amounts(primary, references, details, gate)
    keep("Results.csv", table(comparison))
    counts = {name: sum(r["status"] == name for r in comparison)
              for name in ("closed", "unavailable", "unresolved")}
    records = dict(plan=digest(HERE/"Plan.md"), inputs=digest(HERE/"Inputs.json"),
                   source_files={name: digest(HERE/name) for name in (
                       "calculator/Results.csv", "calculator/Gates.csv", "calculator/SaleReferences.csv",
                       "critic/Results.csv", "critic/Gates.csv", "critic/Exits.csv",
                       "calculator/Freeze.json", "critic/Freeze.json", "inputs.py", "verify.py")},
                   rows=len(comparison), prior_and_open_checks=84, matched_sol_controls=6,
                   stopped=sum(r["reason"] == "stop" for r in comparison),
                   outcomes=counts, same_unit_checks=counts["closed"],
                   results=digest(HERE/"Results.csv"))
    keep("Agreement.json", (json.dumps(records, indent=2, sort_keys=True)+"\n").encode("ascii"))
    print(records["outcomes"], "stopped", records["stopped"])


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    run()
