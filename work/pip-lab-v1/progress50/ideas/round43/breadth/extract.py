"""PIP-377. Source prices only, with original hours reused before extraction."""
from collections import Counter
import csv
from datetime import datetime, UTC
from decimal import Decimal as D
from hashlib import file_digest, sha256
from io import StringIO
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
H = 3600
START, END = [int(datetime(y, m, 1, tzinfo=UTC).timestamp()) for y, m in ((2025, 8), (2026, 12))]
SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FEEDS = ("binance", "kucoin")
COLUMNS = "feed symbol hour open low close".split()
PINS = {
    "source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "source/Picks.csv": "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "ideas/round35/breadth/Hours.csv": "2a00a2c7861a9e3021d656fad15fc878c84c1422455bba79d87a6755e8ee0332",
    "ideas/round35/breadth/Receipt.json": "e70f01e5fe2ae451524efd756e7df23950c1f18e7efc499d4631e5481a0ef15c",
    "ideas/round35/breadth/Freeze.json": "31c645f83e69eb852d7a2d97233300bbeef0bd3af3827e21f7e3620eeaa815a8",
    "ideas/round35/breadth/extract.py": "fea1a3d1a5fde8cea00e24393b5653247c73d41f9445745f2e0eda2b10312906",
    "ideas/round41/breadth/prepare.py": "eb9aac4653d1110885053bb2a294966b5067302757f4e87eadf06cf134d0d857",
    "transfer/history.py": "482726a4a9406b89d73ab176d1e5495b4d5622f8f64c0855340007a9a0ad769b",
}


def verified(name):
    path = ROOT / name
    assert path.resolve() == path and path.is_relative_to(ROOT)
    with path.open("rb") as fp:
        assert file_digest(fp, "sha256").hexdigest() == PINS[name], name
    return path


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("ascii")


def save(name, payload):
    path = HERE / name
    with path.open("xb") as out:
        out.write(payload)
    with path.open("rb") as fp:
        digest = file_digest(fp, "sha256").hexdigest()
    assert digest == sha256(payload).hexdigest()
    print(name, digest)
    return digest


def project(dates, end):
    base = {s: set() for s in SYMS}
    extra = {s: set() for s in SYMS}
    eligible = repeated = extended = late = 0
    for d, s in dates.items():
        if not s:
            continue
        if s not in SYMS or d % (6 * H):
            raise ValueError("Invalid appointment")
        if d + 25 * H >= end:
            late += 1
            continue
        eligible += 1
        base[s].add(d - H)
        base[s].update(range(d + H, d + 26 * H, H))
        if dates[d + 18 * H] == s:
            repeated += 1
            if d + 49 * H < end:
                extended += 1
                extra[s].update(range(d + 26 * H, d + 50 * H, H))
    grid = {s: base[s] | extra[s] for s in SYMS}
    full = sum(map(len, grid.values()))
    baseline = sum(map(len, base.values()))
    return grid, dict(eligible=eligible, late=late, repeated=repeated, extended=extended,
                      requested=26 * eligible + 24 * extended, base_unique=baseline,
                      added_unique=full - baseline, unique=full)


def calendar():
    choices = json.loads(verified("source/Choices.json").read_bytes())
    assert choices["files"]["Picks.csv"] == PINS["source/Picks.csv"]
    book = {f: {} for f in FEEDS}
    with verified("source/Picks.csv").open("r", newline="", encoding="ascii") as fp:
        r = csv.DictReader(fp, strict=True)
        assert r.fieldnames == ["decision", "kucoin", "binance"]
        for t, row in zip(range(START, END, 6 * H), r, strict=True):
            assert row["decision"] == iso(t) and None not in row
            for f in FEEDS:
                assert row[f] in ("", *SYMS)
                book[f][t] = row[f]
    for f in FEEDS:
        assert len(book[f]) == choices["overlap"]["full"]["dates"] == 1948
        assert sum(map(bool, book[f].values())) == choices["overlap"]["full"][f]
    return book


def reuse():
    root = "ideas/round35/breadth/"
    evidence = json.loads(verified(root + "Receipt.json").read_bytes())
    frozen = json.loads(verified(root + "Freeze.json").read_bytes())
    assert evidence["freeze"] == PINS[root + "Freeze.json"]
    assert frozen["programs"]["extract.py"] == PINS[root + "extract.py"]
    assert evidence["files"]["Hours.csv"] == PINS[root + "Hours.csv"]
    assert evidence["missing"] == evidence["duplicates"] == 0
    return verified(root + "Hours.csv"), evidence


def prior_rows(path, feed, grid, count):
    kept = {}
    seen = 0
    last = None
    with path.open("r", encoding="ascii", newline="") as fp:
        r = csv.reader(fp, strict=True)
        assert next(r) == COLUMNS
        for f, s, label, op, low, close in r:
            if f != feed:
                continue
            t = int(datetime.fromisoformat(label).timestamp())
            assert label == iso(t) and s in SYMS and t % H == 0
            assert last is None or last < (s, t)
            last = s, t
            seen += 1
            if t in grid[s]:
                a, b, c = map(D, (op, low, close))
                assert all(v.is_finite() for v in (a, b, c)) and 0 < b <= min(a, c)
                kept[s, t] = (op, low, close)
    assert seen == count
    return kept


def write_tape(writer, feed, grid, cached, fresh, clean):
    iterator = iter(fresh)
    totals = Counter()
    for s in SYMS:
        for t in sorted(grid[s]):
            if (s, t) in cached:
                columns = cached.pop((s, t))
                totals["reused"] += 1
            else:
                item = next(iterator, None)
                if item is None or item[:2] != (s, t):
                    raise ValueError("Missing, duplicate or misordered public price")
                columns = clean(*item[2])
                totals["extracted"] += 1
            writer.writerow((feed, s, iso(t), *columns))
    if cached or next(iterator, None) is not None:
        raise ValueError("Surplus price")
    return dict(totals)


def build(seal):
    book = calendar()
    cache, proof = reuse()
    api = runpy.run_path(str(verified("ideas/round35/breadth/extract.py")))
    stream = runpy.run_path(str(verified("ideas/round41/breadth/prepare.py")))
    pins = runpy.run_path(str(verified("transfer/history.py")))["PIN"]
    assert api["SYMS"] == SYMS and api["FEEDS"] == FEEDS
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    feeds = {}
    for f in FEEDS:
        grid, info = project(book[f], END)
        existing = prior_rows(cache, f, grid, proof["feeds"][f]["emitted"])
        rest = {s: {t for t in grid[s] if (s, t) not in existing} for s in SYMS}
        if f == "binance":
            wanted = set().union(*rest.values())
            raw = stream["binance"](SYMS, wanted, pins)
            fresh = ((s, t, values) for s, t, values in raw if t in rest[s])
        else:
            fresh = api["kucoin"](rest)
        saved = write_tape(writer, f, grid, existing, fresh, api["check_prices"])
        assert sum(saved.values()) == info["unique"]
        assert saved.get("extracted", 0) == sum(map(len, rest.values()))
        feeds[f] = dict(**info, **saved, by_symbol={s: len(grid[s]) for s in SYMS})
        del rest, existing, grid, fresh
    payload = out.getvalue().encode("ascii")
    count = sum(x["unique"] for x in feeds.values())
    assert payload.count(b"\n") == count + 1
    digest = save("Hours.csv", payload)
    save("Receipt.json", encode(dict(freeze=seal, rows=count, feeds=feeds, missing=0, duplicates=0,
                                     files={"Hours.csv": digest})))
    print(feeds)


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    action, *args = sys.argv[1:]
    programs = {p: sha256((HERE / p).read_bytes()).hexdigest() for p in ("extract.py", "test.py")}
    tests = runpy.run_path(str(HERE / "test.py"))["test"](project, write_tape, H)
    print("Synthetic checks", tests)
    if action == "test" and not args:
        print(programs)
    elif action in ("freeze", "extract") and len(args) == 1:
        plan = sha256((HERE.parent / "Plan.md").read_bytes()).hexdigest()
        seal = encode(dict(plan=plan, programs=programs, synthetic=tests, inputs=PINS))
        if action == "freeze":
            assert args == [plan]
            save("Freeze.json", seal)
        else:
            assert args == [sha256(seal).hexdigest()] and (HERE / "Freeze.json").read_bytes() == seal
            try:
                build(args[0])
            except Exception as error:
                save("Withheld.json", encode(dict(freeze=args[0], error=type(error).__name__, detail=str(error)[:160])))
                raise
    else:
        raise SystemExit("test | freeze <plan hash> | extract <freeze hash> after release")
