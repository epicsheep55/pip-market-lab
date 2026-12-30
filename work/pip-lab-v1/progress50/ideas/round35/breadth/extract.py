"""PIP-351. Select historical hour labels only. Never test an exit or balance."""
from collections import Counter
import csv
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
H = 3600
L, U = (int(datetime(y, m, 1, tzinfo=UTC).timestamp()) for y, m in ((2025, 8), (2026, 12)))
FEEDS = ("binance", "kucoin")
SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
PINS = {
    "progress50/source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "progress50/source/Picks.csv": "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "progress50/robustness/round29/Prices.json": "9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42",
    "progress50/robustness/round29/Opportunities.csv": "058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
    "progress50/transfer/history.py": "482726a4a9406b89d73ab176d1e5495b4d5622f8f64c0855340007a9a0ad769b",
    "teams/quantity_hold/Source.json": "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e",
    "teams/quantity_hold/record.py": "938021dde518d1b9c3779244b4dce9abdad3dc1f03a30c13ea16c2c1a1f35589",
    "teams/quantity_hold/replay.py": "361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4",
    "later_archive/Manifest.json": "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6",
}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def packed(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode("ascii")


def pin(path, expected):
    need(path == path.resolve() and path.is_relative_to(LAB), "Outside archive")
    blob = path.read_bytes()
    need(sha256(blob).hexdigest() == expected, "Fingerprint mismatch " + path.name)
    return blob


def raw(name):
    return pin(LAB / name, PINS[name])


def store(name, blob):
    path = HERE / name
    with path.open("xb") as f:
        f.write(blob)
    need(path.read_bytes() == blob, "Saved bytes changed")
    digest = sha256(blob).hexdigest()
    print(name, digest)
    return digest


def rows(name, header):
    reader = csv.DictReader(StringIO(raw(name).decode("ascii")), strict=True)
    need(reader.fieldnames == header.split(), "Column mismatch")
    for r in reader:
        need(None not in r and None not in r.values(), "Malformed record")
        yield r


def projection(required, records, end):
    # Require one status in each arm before merging the time grid.
    remaining = {(f, s, t, cost) for f, s, t in required for cost in (0, 200)}
    eligible = set()
    totals = Counter()
    for f, s, t, m, status in records:
        key = f, s, t, m
        need(key in remaining, "Unexpected or duplicate appointment")
        remaining.remove(key)
        need(status in ("ok", "close", "open"), "Unresolved appointment")
        totals[status] += 1
        if status == "ok":
            eligible.add((f, s, t))
    need(not remaining, "Missing fee arm")
    grid = {f: {s: set() for s in SYMS} for f in FEEDS}
    for f, s, t in eligible:
        need(t + 25 * H < end, "Required hour beyond common end")
        grid[f][s].update(range(t + H, t + 26 * H, H))
    return grid, Counter(f for f, _, _ in eligible), totals


def calendar():
    original = json.loads(raw("progress50/source/Choices.json"))
    prices = json.loads(raw("progress50/robustness/round29/Prices.json"))
    need(original["files"]["Picks.csv"] == PINS["progress50/source/Picks.csv"], "Wrong picks")
    need(prices["table"] == PINS["progress50/robustness/round29/Opportunities.csv"], "Wrong appointments")
    need(prices["inputs"]["source/Choices.json"] == PINS["progress50/source/Choices.json"], "Wrong selection")
    need(D(prices["cap"]) == D(".62") and prices["missing"] == prices["unresolved"] == 0, "Incomplete source")
    required = set()
    dates = {iso(t): t for t in range(L, U, 6 * H)}
    original_rows = rows("progress50/source/Picks.csv", "decision kucoin binance")
    for (stamp, t), r in zip(dates.items(), original_rows, strict=True):
        need(r["decision"] == stamp, "Duplicate or missing review")
        for f in FEEDS:
            if r[f]:
                need(r[f] in SYMS, "Unknown symbol")
                required.add((f, r[f], t))
    cols = "feed micro decision symbol status entry exit reason units buy sell debit credit net gross origin"
    appointments = rows("progress50/robustness/round29/Opportunities.csv", cols)
    def statuses():
        for r in appointments:
            d = dates[r["decision"]]
            if r["status"] == "ok":
                need(r["entry"] == iso(d + H), "Different entry time")
            yield r["feed"], r["symbol"], d, int(r["micro"]), r["status"]
    grid, eligible, counts = projection(required, statuses(), U)
    need(counts == prices["statuses"] and counts.total() == prices["size"], "Status mismatch")
    return grid, eligible, counts


def check_prices(op, high, low, close):
    need(all(isinstance(v, D) and v.is_finite() and v > 0 for v in (op, high, low, close)), "Invalid bar")
    need(low <= min(op, close) <= max(op, close) <= high, "OHLC bounds")
    return tuple(format(v, "f") for v in (op, low, close))


def binance(grid):
    name = "progress50/transfer/history.py"
    raw(name)
    loader = runpy.run_path(str(LAB / name))
    tape, info = loader["other"]()
    manifest = json.loads(raw("later_archive/Manifest.json"))
    need(manifest["complete"] and manifest["error"] is None, "Incomplete archive manifest")
    hashes = {item["file"]: item["sha256"] for item in manifest["sources"]}
    need(len(hashes) == 28 and hashes == info["zip"], "Wrong public archive")
    need(info["missing_bars"] == 0 and info["checked_later_pairs"] == 28, "Missing Binance prices")
    for s in SYMS:
        for t in sorted(grid[s]):
            bar = tape.bar(s + "USDT", t // H)
            need(bar is not None, "Missing Binance hour")
            yield s, t, tuple(D(str(x)) for x in bar[:4])


def kucoin(grid):
    info = json.loads(raw("teams/quantity_hold/Source.json"))
    need(not info["stopped"] and set(info["sha256"]) == set(SYMS), "Incomplete KuCoin manifest")
    for name in ("teams/quantity_hold/record.py", "teams/quantity_hold/replay.py"):
        raw(name)
    target = LAB / "teams/quantity_hold"
    sys.path.insert(0, str(target))
    try:
        loader = runpy.run_path(str(target / "replay.py"))
        need(Path(sys.modules["record"].__file__) == target / "record.py", "Wrong KuCoin loader")
    finally:
        sys.path.pop(0)
        sys.modules.pop("record", None)
    for s in SYMS:
        if not grid[s]:
            continue
        blob = pin(LAB / "venue_public" / (s + ".csv"), info["sha256"][s])
        book, audit = loader["parse"](blob)
        need(not audit["missing"] and not audit["invalid"] and audit["rows"] == audit["valid"], "Invalid KuCoin tape")
        for t in sorted(grid[s]):
            need(t in book, "Missing KuCoin hour")
            bar = book[t]
            yield s, t, (bar.o, bar.h, bar.l, bar.c)
        del book, blob


def emit(writer, feed, grid, labels):
    expected = ((s, t) for s in SYMS for t in sorted(grid[s]))
    by_symbol = Counter()
    for (s, t), (symbol, hour, values) in zip(expected, labels, strict=True):
        need((s, t) == (symbol, hour), "Wrong, missing or duplicate price key")
        writer.writerow((feed, s, iso(t), *check_prices(*values)))
        by_symbol[s] += 1
    return by_symbol


def extract(freeze):
    grid, eligible, statuses = calendar()
    stream = StringIO()
    output = csv.writer(stream, lineterminator="\n")
    output.writerow("feed symbol hour open low close".split())
    stats = {}
    for feed, source in (("binance", binance), ("kucoin", kucoin)):
        # Exhaust and release one generator before loading the next source.
        wanted = grid[feed]
        ids = emit(output, feed, wanted, source(wanted))
        required = sum(map(len, wanted.values()))
        need(ids.total() == required, "Incomplete projection")
        stats[feed] = dict(eligible=eligible[feed], requested=25 * eligible[feed],
                           overlapping_hours=25 * eligible[feed] - required, unique=required,
                           emitted=ids.total(), by_symbol=ids, missing=0, duplicates=0)
    payload = stream.getvalue().encode("ascii")
    count = sum(r["emitted"] for r in stats.values())
    need(payload.count(b"\n") == count + 1, "Invalid row count")
    output_pin = store("Hours.csv", payload)
    store("Receipt.json", packed(dict(freeze=freeze, statuses=statuses, rows=count, feeds=stats,
                                     missing=0, duplicates=0, files={"Hours.csv": output_pin})))
    print(stats)


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    mode, *args = sys.argv[1:]
    tests = runpy.run_path(str(HERE / "test.py"))["test"](projection, emit, H)
    programs = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in ("extract.py", "test.py")}
    print("Synthetic checks", tests)
    if mode == "test" and not args:
        print(programs)
    elif mode in ("freeze", "extract") and len(args) == 1:
        plan = HERE.parent / "Plan.md"
        digest = sha256(plan.read_bytes()).hexdigest()
        seal = packed(dict(plan=digest, synthetic=tests, programs=programs, inputs=PINS))
        if mode == "freeze":
            need(digest == args[0], "Plan fingerprint mismatch")
            store("Freeze.json", seal)
        else:
            need(pin(HERE / "Freeze.json", args[0]) == seal, "Freeze changed")
            try:
                extract(args[0])
            except Exception as error:
                store("Withheld.json", packed(dict(freeze=args[0], complete=False, error=type(error).__name__,
                                                  detail=str(error)[:160])))
                raise
    else:
        raise SystemExit("test | freeze <plan hash> | extract <freeze hash> after release")
