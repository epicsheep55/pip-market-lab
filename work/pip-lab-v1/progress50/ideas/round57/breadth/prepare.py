"""PIP-419. Filter the pinned PIP-388 schedule using completed past closes."""
from collections import Counter
import csv
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
IDEAS, LAB = HERE.parents[1], HERE.parents[3]
PLAN = "f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139"
PREVIOUS = "fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf"
R47 = "progress50/ideas/round47/breadth/"
RECON = "progress50/ideas/round51/breadth/reconstruct.py"
RULES = "teams/quantity_hold/Rules.json"
INPUTS = {
    R47+"Receipt.json": "5d30995629899edda5d763b1c67a8b73bf2a8b54fb1b6f1a4d7393d311dff68e",
    R47+"Choices.csv": "a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7",
    R47+"Ranks.csv": "4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355",
    RECON: "80f8920170d33c6266458282e71c9a1603f78efaa0e9b9538cab848579512a59",
    RULES: "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
}
FEEDS = ("kucoin", "binance")
FIELDS = ("candidate", "base", "extra", "winner")
GUARD = ("symbol", "micro", "prior", "latest", "status", "units", "buy", "sell", "debit", "credit", "net")


def save(name, payload):
    path = HERE / name
    with path.open("xb") as fp:
        fp.write(payload)
    assert path.read_bytes() == payload
    digest = sha256(payload).hexdigest()
    print(name, digest)
    return digest


def exact(x):
    if not isinstance(x, Decimal):
        return x
    v = format(x, "f")
    return v.rstrip("0").rstrip(".") if "." in v else v


def build(gate, calendar, stream, reader, pins, original, rules):
    names, dates, hours = gate["SYMS"], calendar["DATES"], calendar["HOURS"]
    stamp, encode = calendar["stamp"], calendar["encode"]
    assert names == reader["SYMS"] and len(dates) == 1948 and dates[-488] == calendar["R"]
    ranks, guards, choices, stats = [], [], [], {}
    for feed in FEEDS:
        source = (reader["kucoin"]({s: hours for s in names}) if feed == "kucoin"
                  else stream["binance"](names, hours, pins))
        book = calendar["consume"](source, names, hours)
        selection, results = [], []
        for d in dates:
            when = stamp(d)
            sample = calendar["windows"](book, (d - hours.start) // 3600)
            candidate = original[feed][when]
            if gate.get("verify_original"):
                assert gate["verify_original"](feed, when, sample) == candidate
            r, checks = gate["evaluate"](sample, candidate, rules)
            assert r["candidate"] == candidate and r["winner"] in ("", candidate)
            assert [row["micro"] for row in checks] == ([0, 200] if candidate else [])
            ranks.append((feed, when, *(r[key] for key in FIELDS)))
            for row in checks:
                guards.append((feed, when, *(exact(row[key]) for key in GUARD)))
            selection.append(r["winner"])
            results.append(r)
        del source, sample, book
        choices.append(selection)
        for label, offset in (("full", 0), ("restart", len(dates)-488)):
            subset = results[offset:]
            reasons = Counter("chosen" if r["winner"] else r["base"] if r["base"] != "pass"
                              else r["extra"] for r in subset)
            symbols = Counter(s for s in selection[offset:] if s)
            counts = {key: Counter(r[key] for r in subset) for key in ("base", "extra")}
            assert reasons["chosen"] == symbols.total()
            stats[feed+"|"+label] = dict(dates=len(subset), reasons=reasons, symbols=symbols,
                                         original=sum(bool(r["candidate"]) for r in subset), **counts)
    schedule = [(stamp(t), k, b) for t, k, b in zip(dates, *choices, strict=True)]
    assert len(ranks) == 3896 and len(guards) == 2*sum(stats[f+"|full"]["original"] for f in FEEDS)
    return {"Choices.csv": encode("decision kucoin binance", schedule),
            "Ranks.csv": encode("feed decision " + " ".join(FIELDS), ranks),
            "Guard.csv": encode("feed decision " + " ".join(GUARD), guards)}, dict(
                counts=stats, missing=0, duplicates=0, hours_per_symbol=len(hours),
                first=stamp(hours[0]), last=stamp(hours[-1]), guard_rows=len(guards))


def select(gate, calendar, stream, reader, pins):
    for name, digest in INPUTS.items():
        stream["verify"](LAB / name, digest)
    prior = json.loads((LAB / (R47+"Receipt.json")).read_bytes())
    assert prior["freeze"] == PREVIOUS and prior["missing"] == prior["duplicates"] == 0
    assert prior["files"] == {n: INPUTS[R47+n] for n in ("Choices.csv", "Ranks.csv")}
    rules = {s: {k: Decimal(v) for k, v in terms.items()}
             for s, terms in json.loads((LAB / RULES).read_bytes()).items()}
    assert set(rules) == set(gate["SYMS"])
    with (LAB / (R47+"Choices.csv")).open(newline="", encoding="ascii") as fp:
        records = csv.DictReader(fp)
        assert records.fieldnames == ["decision", *FEEDS]
        rows = list(records)
    assert [r["decision"] for r in rows] == list(map(calendar["stamp"], calendar["DATES"]))
    original = {f: {row["decision"]: row[f] for row in rows} for f in FEEDS}
    signature = runpy.run_path(str(LAB / RECON))["signature"]
    digest = sha256(b"feed,decision,rising,down_hours,BNB,BTC,ETH,SOL,TAO,XRP,ZEC,maximum,ties,winner\n")

    def verify_original(feed, when, sample):
        fields = signature(list(zip(*(sample[s] for s in gate["SYMS"]), strict=True)))
        digest.update((",".join(map(str, (feed, when, *fields))) + "\n").encode("ascii"))
        return fields[-1]

    outputs, report = build(dict(gate, verify_original=verify_original), calendar, stream,
                            reader, pins, original, rules)
    assert digest.hexdigest() == prior["files"]["Ranks.csv"]
    for name, item in report["counts"].items():
        assert item["original"] == prior["counts"][name]["reasons"]["chosen"]
    assert all(report[k] == prior[k] for k in ("hours_per_symbol", "first", "last"))
    report.update(original_ranks_reproduced=digest.hexdigest(), original_choice_disagreements=0)
    return outputs, report


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    assert sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
    action, *args = sys.argv[1:]
    prior = (IDEAS / "round47/breadth/Freeze.json").read_bytes()
    assert sha256(prior).hexdigest() == PREVIOUS
    reader_path = IDEAS / "round41/breadth/prepare.py"
    assert sha256(reader_path.read_bytes()).hexdigest() == json.loads(prior)["reader"]
    assert sha256((HERE.parent / "Plan.md").read_bytes()).hexdigest() == PLAN
    stream = runpy.run_path(str(reader_path))
    assert stream["COMMON"] == json.loads(prior)["helpers"]
    for key, expected in stream["COMMON"].items():
        stream["verify"](stream["LAB"] / key, expected)
    calendar, reader, meta = (runpy.run_path(str(stream["LAB"] / key)) for key in stream["COMMON"])
    programs = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in ("prepare.py", "gate.py", "test.py")}
    gate = runpy.run_path(str(HERE / "gate.py"))
    tests = dict(guard=runpy.run_path(str(HERE / "test.py"))["test"](gate),
                 clock=calendar["pipeline_tests"](), binary=stream["binary_tests"]())
    seal = calendar["pack"](dict(plan=PLAN, prior=PREVIOUS, inputs=INPUTS, programs=programs, synthetic=tests))
    print(tests)
    if action == "freeze" and not args:
        save("Freeze.json", seal)
    elif action == "select" and len(args) == 1:
        assert sha256(seal).hexdigest() == args[0] and (HERE / "Freeze.json").read_bytes() == seal
        outputs, evidence = select(gate, calendar, stream, reader, meta["PIN"])
        files = {name: save(name, buf) for name, buf in outputs.items()}
        save("Receipt.json", calendar["pack"](dict(freeze=args[0], files=files, **evidence)))
        print(evidence)
    else:
        raise SystemExit("freeze, then select <freeze hash>")
