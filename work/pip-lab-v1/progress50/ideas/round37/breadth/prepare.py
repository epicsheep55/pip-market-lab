"""PIP-359 single historical selection pass. No pricing of purchases or exits."""
from collections import Counter
import csv
from datetime import datetime, UTC
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
READER = HERE.parents[1] / "round35/breadth/extract.py"
READ_PIN = "fea1a3d1a5fde8cea00e24393b5653247c73d41f9445745f2e0eda2b10312906"
FEEDS = ("kucoin", "binance")
H = 3600
L, R, U = (int(datetime(y, m, 1, tzinfo=UTC).timestamp()) for y, m in ((2025, 8), (2026, 8), (2026, 12)))
DATES = range(L, U, 6 * H)
FIRST = L - 168 * H
HOURS = range(FIRST, DATES[-1], H)


def stamp(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def encode(header, records):
    f = StringIO()
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(header.split())
    writer.writerows(records)
    return f.getvalue().encode("ascii")


def pack(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode("ascii")


def save(name, data):
    path = HERE / name
    with path.open("xb") as f:
        f.write(data)
    assert path.read_bytes() == data
    digest = sha256(data).hexdigest()
    print(name, digest)
    return digest


def consume(records, syms, labels):
    prices = {}
    source = iter(records)
    for s in syms:
        seq = []
        for t in labels:
            record = next(source, None)
            if record is None or record[:2] != (s, t):
                raise ValueError("Missing, duplicate or misordered hourly price")
            close = record[2][3]
            if not close.is_finite() or close <= 0:
                raise ValueError("Invalid hourly close")
            seq.append(close)
        prices[s] = tuple(seq)
    if next(source, None) is not None:
        raise ValueError("Unexpected trailing prices")
    return prices


def windows(book, offset):
    if offset < 168 or any(len(seq) < offset for seq in book.values()):
        raise ValueError("Incomplete 168-hour window")
    return {s: seq[offset - 168:offset] for s, seq in book.items()}


def pipeline_tests():
    from decimal import Decimal as D
    d = [("SOL", i, (D(1), D(3), D(1), D(i + 1))) for i in range(169)]
    book = consume(d, ("SOL",), range(169))
    assert windows(book, 168)["SOL"] == tuple(D(x) for x in range(1, 169))
    assert windows(book, 169)["SOL"] == tuple(D(x) for x in range(2, 170))
    for bad in (d[:-1], d + d[-1:], d[:1] + d, d[1:] + d[:1]):
        try:
            consume(bad, ("SOL",), range(169))
        except ValueError:
            continue
        raise AssertionError("Accepted malformed hourly labels")
    return 6


def generate(gate):
    # Reuse only the two verified archive readers. No appointment, vote or fee data.
    loader = runpy.run_path(str(READER))
    names = gate["SYMS"]
    assert loader["SYMS"] == names and len(DATES) == 1948 and DATES[-488] == R
    grid = {s: HOURS for s in names}
    choices = []
    ranks = []
    report = {}
    for feed in FEEDS:
        prices = consume(loader[feed](grid), names, HOURS)
        selected = []
        start_index = len(ranks)
        for d in DATES:
            result = gate["evaluate"](windows(prices, (d - FIRST) // H))
            selected.append(result["symbol"])
            ranks.append((feed, stamp(d), *(result[field] for field in
                          ("risers", "decliners", "lowest", "ties", "symbol"))))
        del prices
        choices.append(selected)
        for label, start in (("full", 0), ("restart", len(DATES) - 488)):
            rows = ranks[start_index + start:]
            reasons = Counter("market" if rises < 4 else "no_decliner" if not downs else
                              "tie" if ties > 1 else "chosen"
                              for _, _, rises, downs, _, ties, _ in rows)
            assert reasons["chosen"] == sum(bool(s) for s in selected[start:])
            report[feed + "|" + label] = dict(dates=len(rows), reasons=reasons,
                                                symbols=Counter(s for s in selected[start:] if s))
    schedule = [(stamp(t), k, b) for t, k, b in zip(DATES, *choices, strict=True)]
    assert len(schedule) == 1948 and len(ranks) == 3896
    return {"Choices.csv": encode("decision kucoin binance", schedule),
            "Ranks.csv": encode("feed decision risers decliners lowest ties symbol", ranks)}, report


if __name__ == "__main__":
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3, 12) and sha256(READER.read_bytes()).hexdigest() == READ_PIN
    action, *params = sys.argv[1:]
    programs = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in ("gate.py", "test.py", "prepare.py")}
    gate = runpy.run_path(str(HERE / "gate.py"))
    tests = runpy.run_path(str(HERE / "test.py"))["test"](gate)
    checks = dict(ranking=tests, pipeline=pipeline_tests())
    print(checks)
    if action == "test" and not params:
        print(programs)
    elif action in ("freeze", "select") and len(params) == 1:
        plan = sha256((HERE.parent / "Plan.md").read_bytes()).hexdigest()
        seal = pack(dict(plan=plan, reader=READ_PIN, programs=programs, synthetic=checks))
        if action == "freeze":
            assert params[0] == plan
            save("Freeze.json", seal)
        else:
            assert (HERE / "Freeze.json").read_bytes() == seal and sha256(seal).hexdigest() == params[0]
            data, evidence = generate(gate)
            files = {name: save(name, blob) for name, blob in data.items()}
            result = dict(freeze=params[0], files=files, counts=evidence, hours_per_symbol=len(HOURS),
                          start=stamp(FIRST), last=stamp(HOURS[-1]), missing=0, duplicates=0)
            save("Receipt.json", pack(result))
            print(evidence)
    else:
        raise SystemExit("test | freeze <plan hash> | select <freeze hash> after release")
