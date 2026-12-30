"""PIP-395. Same frozen market readers and 168-close windows as PIP-388."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
IDEAS = HERE.parents[1]
PLAN = "68289a073abb1065217747c723ab54a8500fc94c6bea2ccb46e45f31c2918e64"
PREVIOUS = "fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf"


def save(name, payload):
    path = HERE / name
    with path.open("xb") as fp:
        fp.write(payload)
    assert path.read_bytes() == payload
    digest = sha256(payload).hexdigest()
    print(name, digest)
    return digest


def build(gate, calendar, stream, reader, pins):
    names, dates, hours = gate["SYMS"], calendar["DATES"], calendar["HOURS"]
    stamp, encode = calendar["stamp"], calendar["encode"]
    assert names == reader["SYMS"] and len(dates) == 1948 and dates[-488] == calendar["R"]
    fields = ("rising", *names, "maximum", "ties", "winner")
    ranks, choices, stats = [], [], {}
    for feed in ("kucoin", "binance"):
        source = (reader["kucoin"]({s: hours for s in names}) if feed == "kucoin"
                  else stream["binance"](names, hours, pins))
        book = calendar["consume"](source, names, hours)
        selection, reasons = [], []
        for d in dates:
            sample = calendar["windows"](book, (d - hours.start) // 3600)
            r = gate["evaluate"](sample)
            ranks.append((feed, stamp(d), *(r[key] for key in fields)))
            selection.append(r["winner"])
            reasons.append("market" if r["rising"] < 4 else "excluded" if not r["maximum"]
                           else "nonpositive" if int(r["maximum"].split("/")[0]) <= 0
                           else "tie" if r["ties"] > 1 else "chosen")
        del source, sample, book
        choices.append(selection)
        for label, offset in (("full", 0), ("restart", len(dates)-488)):
            counts = Counter(reasons[offset:])
            symbols = Counter(s for s in selection[offset:] if s)
            assert counts["chosen"] == symbols.total()
            stats[feed+"|"+label] = dict(dates=counts.total(), reasons=counts, symbols=symbols)
    schedule = [(stamp(t), k, b) for t, k, b in zip(dates, *choices, strict=True)]
    assert len(ranks) == 3896
    return {"Choices.csv": encode("decision kucoin binance", schedule),
            "Ranks.csv": encode("feed decision " + " ".join(fields), ranks)}, dict(
                counts=stats, missing=0, duplicates=0, hours_per_symbol=len(hours),
                first=stamp(hours[0]), last=stamp(hours[-1]))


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
    tests = dict(ranking=runpy.run_path(str(HERE / "test.py"))["test"](gate),
                 clock=calendar["pipeline_tests"](), binary=stream["binary_tests"]())
    seal = calendar["pack"](dict(plan=PLAN, prior=PREVIOUS, programs=programs, synthetic=tests))
    print(tests)
    if action == "freeze" and not args:
        save("Freeze.json", seal)
    elif action == "select" and len(args) == 1:
        assert sha256(seal).hexdigest() == args[0] and (HERE / "Freeze.json").read_bytes() == seal
        outputs, evidence = build(gate, calendar, stream, reader, meta["PIN"])
        files = {name: save(name, buf) for name, buf in outputs.items()}
        save("Receipt.json", calendar["pack"](dict(freeze=args[0], files=files, **evidence)))
        print(evidence)
    else:
        raise SystemExit("freeze, then select <freeze hash>")
