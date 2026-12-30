"""Three offline starts, independent initial gates, no nominations or resubmissions."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from decimal import Decimal as D, ROUND_FLOOR, getcontext
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Use Python 3.12 -B -I -S")

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
Q = LAB / "teams/quantity_hold"
P = LAB / "progress50"
PINS = {
    "progress50/ideas/round15/Plan.md": "f0fa96894fdf85215121527105d9cb5d49ac87e4e36a1644a2aadd929c1cd73a",
    "progress50/timing/Plan.md": "0ce438f681e54773ee463ee53d1380b43d130ebe432663a5c1f446155995cf8a",
    "progress50/support/Setup-v2.json": "ddf284a842d5b3b61a11a5e33dc965d281811c99de79346f97a698abd4704b71",
    "progress50/support/Inputs.json": "9852d7e55b6d38e5ea3ee70e717902ee60f289360ff3e770f4630a3f3068a5a3",
    "teams/quantity_hold/Rules.json": "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    "teams/quantity_hold/Source.json": "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e",
    "teams/quantity_hold/replay.py": "361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4",
    "teams/quantity_hold/record.py": "938021dde518d1b9c3779244b4dce9abdad3dc1f03a30c13ea16c2c1a1f35589",
}


def sha(path):
    assert path == path.resolve() and path.is_relative_to(LAB)
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def check(path, pin):
    assert sha(path) == pin, path.name


seal = read(HERE / "Freeze.json")
check(HERE / "calculate.py", seal["calculate.py"])
check(HERE / "test.py", seal["test.py"])
assert seal["plan"] == PINS["progress50/ideas/round15/Plan.md"]
for filename, pin in PINS.items():
    check(LAB / filename, pin)
setup = read(P / "support/Setup-v2.json")
for filename in ("transfer/history.py", "support/prepare_v2.py"):
    check(P / filename, setup[filename])
sys.path[:0] = [str(Q), str(P / "transfer")]
import replay as v
import history
from record import dec

assert Path(v.__file__) == Q / "replay.py"
assert Path(history.__file__) == P / "transfer/history.py"
assert getcontext().prec >= 50
H = 3600
START = D(8)
CAP = min(D(".62"), START / 10, D(".82"))
UP = D("1.001")
DOWN = D(".999")
STOP = D(".85")
WINDOWS = {
    "early": (v.epoch("2024-07-08"), v.epoch("2025-07-25")),
    "later": (v.epoch("2025-08-01"), v.epoch("2026-12-28")),
    "recent": (v.epoch("2026-08-01"), v.epoch("2026-12-28")),
}
HEADER = ("period micro symbol mode status prior_ok entry_ok units buy principal debit "
          "exit reason sell gross_sale credit net cash hours missing_marks").split()


def prices():
    old, info = history.other()
    check(P / "transfer/Receipt.json", setup["transfer/Receipt.json"])
    assert json.loads(json.dumps(info)) == read(P / "transfer/Receipt.json")["extra_archive"]
    early = history.slice_market(old, *WINDOWS["early"], v)
    del old
    venue = LAB / "venue_public"
    source = read(Q / "Source.json")
    check(venue / "Manifest.json", source["manifest"])
    manifest = read(venue / "Manifest.json")
    assert source["stopped"] is False and source["sha256"] == read(P / "support/Inputs.json")["source"]
    later = {}
    warnings = {}
    for s in v.TICKERS:
        p = venue / (s + ".csv")
        assert manifest["files"][p.name] == source["sha256"][s]
        assert manifest["missing"][s] == source["missing"][s] == 0
        check(p, source["sha256"][s])
        later[s], meta = v.parse(p.read_bytes())
        assert not meta["missing"] and not meta["invalid"] and meta["valid"] == 12504
        warnings[s] = len(meta["turnover_price_warnings"])
    books = {"early": early, "later": later, "recent": later}
    counts = {}
    for label, (left, right) in WINDOWS.items():
        hours = range(left - 168 * H, right, H)
        counts[label] = len(hours)
        for s in v.TICKERS:
            for t in hours:
                bar = books[label][s][t]
                assert all(x.is_finite() and x > 0 for x in (bar.o, bar.h, bar.l, bar.c))
                assert bar.l <= min(bar.o, bar.c) <= max(bar.o, bar.c) <= bar.h
    return books, dict(hours_per_name_with_warmup=counts, turnover_warnings=warnings)


def limits(r, price, units):
    amount = price * units
    tests = (("zero_price", price <= 0), ("tick", price % r.tick != 0),
             ("base_min", units < r.minimum), ("base_max", units > r.maximum),
             ("base_step", units % r.step != 0), ("min_funds", amount < r.min_funds),
             ("quote_min", amount < r.quote_min), ("quote_max", amount > r.quote_max))
    return [name for name, bad in tests if bad]


def gate(ref, r, fixed):
    buy = v.ticked(ref, r, 10, True)
    units = ((CAP - fixed) / (buy * UP * r.step)).to_integral_value(rounding=ROUND_FLOOR) * r.step
    principal = buy * units
    debit = principal * UP + fixed
    assert debit <= CAP < debit + buy * UP * r.step
    stress = v.ticked(buy * STOP, r, 10, False)
    failed = limits(r, buy, units)
    if principal < D(".42"):
        failed.append("lot_floor")
    failed.extend("stress_" + why for why in limits(r, stress, units))
    return dict(ref=ref, buy=buy, units=units, principal=principal, debit=debit,
                stress=stress, failed="|".join(failed), ok=int(not failed))


def path(key, mode, prior, opening, bars, entry, last, rule, fixed):
    result = dict.fromkeys(HEADER, "")
    result.update(key, mode=mode, status="unavailable", prior_ok=prior["ok"],
                  entry_ok=opening["ok"], missing_marks=0)
    if not (prior["ok"] and opening["ok"]):
        return result, None
    for name in ("units", "buy", "principal", "debit"):
        result[name] = opening[name]
    result["status"] = "unresolved"
    level = result["buy"] * STOP
    q = result["units"]
    for at in range(entry, last + H, H):
        bar = bars.get(at)
        if bar is None:
            if at < last:
                result["missing_marks"] += 1
            return result, None
        if at == last:
            reason, ref = "time", bar.o
        elif mode == "stop" and bar.l <= level:
            reason, ref = "stop", min(level, bar.o)
        else:
            mark = v.ticked(bar.c, rule, 10, False)
            if limits(rule, mark, q):
                result["missing_marks"] += 1
            continue
        sell = v.ticked(ref, rule, 10, False)
        if limits(rule, sell, q) or result["missing_marks"]:
            return result, None
        gross = sell * q
        credit = gross * DOWN - fixed
        net = credit - result["debit"]
        result.update(status="closed", exit=v.iso(at), reason=reason, sell=sell,
                      gross_sale=gross, credit=credit, net=net, cash=START + net,
                      hours=(at - entry) // H)
        return result, ref
    raise AssertionError("no final opening")


def table(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: dec(x) if isinstance(x, D) else x for k, x in row.items()})
    return out.getvalue().encode("ascii")


def run():
    rules = {s: v.Rule(**{k: D(x) for k, x in raw.items()})
             for s, raw in read(Q / "Rules.json").items()}
    assert tuple(rules) == tuple(v.TICKERS)
    books, report = prices()
    gates, rows, refs = [], [], []
    for period, (d, end) in WINDOWS.items():
        for micro in (0, 200):
            fixed = D(micro) / 1_000_000
            for s, rule in rules.items():
                key = dict(period=period, micro=micro, symbol=s)
                bars = books[period][s]
                prior = gate(bars[d-H].c, rule, fixed)
                opening = gate(bars[d+H].o, rule, fixed)
                diagnostic = key.copy()
                for prefix, gate_test in (("prior", prior), ("entry", opening)):
                    diagnostic.update({prefix+"_"+k: x for k, x in gate_test.items()})
                gates.append(diagnostic)
                for mode in ("hold", "stop"):
                    result, ref = path(key, mode, prior, opening, bars, d+H, end-H, rule, fixed)
                    rows.append(result)
                    if ref is not None:
                        refs.append(dict(key, mode=mode, sale_ref=ref))
    assert len(gates) == 42 and len(rows) == 84
    assert len({tuple(r[k] for k in HEADER[:4]) for r in rows}) == 84
    assert all(a["units"] == b["units"] and a["debit"] == b["debit"]
               for a, b in zip(rows[::2], rows[1::2], strict=True))
    report["status"] = Counter(r["status"] for r in rows)
    report["missing_marks"] = sum(r["missing_marks"] for r in rows)
    report["stops"] = sum(r["reason"] == "stop" for r in rows)
    report["first_binding_gate"] = Counter("prior" if not r["prior_ok"] else
                                         "entry" if not r["entry_ok"] else "pass" for r in gates)
    files = {"Gates.csv": table(gates), "Results.csv": table(rows),
             "SaleReferences.csv": table(refs) if refs else b"period,micro,symbol,mode,sale_ref\n"}
    report["sha256"] = {name: hashlib.sha256(blob).hexdigest() for name, blob in files.items()}
    files["Summary.json"] = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode("ascii")
    return files


if __name__ == "__main__":
    command, = sys.argv[1:]
    assert command in ("save", "verify")
    files = run()
    for filename, body in files.items():
        p = HERE / filename
        if command == "save":
            with p.open("xb") as f:
                f.write(body)
        assert p.read_bytes() == body, filename
    print(files["Summary.json"].decode("ascii"))
