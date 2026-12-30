"""PIP-336. Two independent filters of original nominations. No account data."""
from collections import Counter
import csv
from datetime import datetime, UTC
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
PLAN = "92dce3cc484c2dadc4308678e4507efdf8886ffa15b6cd36b5daec591cf833fa"
GATE = "2488e4fe835d807925488ed2b7d4e12c3f46fe019665d214a00c0a3f5959f7a3"
PINS = {
    "progress50/source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "progress50/source/Picks.csv": "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "teams/quantity_hold/Source.json": "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e",
    "teams/net_hold/record.py": "a7e9ec77a86ba23ba43c300ac48b55b58a52da50035532411ba8c7e3253bc88b",
    "teams/net_hold/data.py": "2baa6812ce9fab12e5da676553b73144aa944c3162fb78093612721be7237b7d",
    "inputs/majors.bin": "7f0daa28f075b9fd1d5baba316e68fe18fdf85448f1616b408bcf50882d8c614",
    "inputs/majors.json": "1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32",
    "later_archive/Manifest.json": "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6",
}
H = 3600
L, R, U = [int(datetime(y, m, 1, tzinfo=UTC).timestamp()) for y, m in ((2025, 8), (2026, 8), (2026, 12))]
LEFT = L - 168 * H
DATES = range(L, U, 6 * H)
FEEDS = ("kucoin", "binance")


def pin(path, expected):
    assert path == path.resolve() and path.is_relative_to(LAB)
    buf = path.read_bytes()
    assert sha256(buf).hexdigest() == expected, path.name
    return buf


def iso(sec):
    return datetime.fromtimestamp(sec, UTC).strftime("%Y-%m-%dT%H:%MZ")


def pack(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("ascii")


def table(header, rows):
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue().encode("ascii")


def save(name, buf):
    path = HERE / name
    with path.open("xb") as f:
        f.write(buf)
    assert path.read_bytes() == buf
    print(name, sha256(buf).hexdigest())
    return sha256(buf).hexdigest()


def test(screen, names):
    assert screen("", L, None) == ("", None)
    def example(s, n, own):
        rising = [x for x in names if x != s][:n]
        rows = {}
        for x in names:
            last = own if x == s else (2 if x in rising else 1)
            rows[x] = [(L - (169 - i) * H, D(1 if i == 0 else last if i == 168 else 8))
                       for i in range(169)]
        return rows
    for s in names:
        for n in range(7):
            for own in ("0.5", "1", "9"):
                assert screen(s, L, example(s, n, own)) == (s if n >= 4 else "", n)
    for replacement in (None, (L - 100 * H, D(1)), (L - 99 * H, D(0)), (L - 99 * H, D("NaN"))):
        rows = example("BTC", 4, 1)
        if replacement is None:
            del rows["ETH"][70]
        else:
            rows["ETH"][70] = replacement
        try:
            screen("BTC", L, rows)
        except ValueError:
            continue
        raise AssertionError("Malformed history accepted")
    return 1 + 7 * 7 * 3 + 4


def kucoin(names, raw):
    info = json.loads(raw("teams/quantity_hold/Source.json"))
    assert not info["stopped"] and set(info["sha256"]) == set(names)
    book = {}
    for ticker in names:
        blob = pin(LAB / "venue_public" / (ticker + ".csv"), info["sha256"][ticker])
        rows = csv.reader(StringIO(blob.decode("ascii")), strict=True)
        assert next(rows) == "epoch open high low close volume turnover".split()
        prices = []
        expected = LEFT
        for label, op, high, low, close, volume, turnover in rows:
            assert int(label) == expected
            op, high, low, close, volume, turnover = map(D, (op, high, low, close, volume, turnover))
            assert all(x.is_finite() and x > 0 for x in (op, high, low, close, volume, turnover))
            assert low <= min(op, close) <= max(op, close) <= high
            if expected < U:
                prices.append((expected, close))
            expected += H
        assert expected == U + 27 * 24 * H
        book[ticker] = prices
    return book


def binance(names, raw):
    for key in ("teams/net_hold/record.py", "teams/net_hold/data.py", "inputs/majors.bin", "inputs/majors.json"):
        raw(key)
    manifest = json.loads(raw("later_archive/Manifest.json"))
    assert manifest["complete"] and manifest["error"] is None and manifest["hours"] == 20496
    required = {(s + "USDT", f"2026-{m:02}") for s in names for m in range(8, 12)}
    for ref in manifest["sources"]:
        symbol, month = ref["symbol"], ref["month"]
        required.remove((symbol, month))
        archive = f"{symbol}-1h-{month}.zip"
        assert ref["file"] == archive and ref["missing"] == ref["inactive"] == 0
        pin(LAB / "later_archive" / archive, ref["sha256"])
        pin(LAB / "later_archive" / (archive + ".CHECKSUM"), ref["checksum_sha256"])
    assert not required
    target = LAB / "teams/net_hold"
    sys.path.insert(0, str(target))
    try:
        existing = runpy.run_path(str(target / "data.py"))
        assert Path(sys.modules["record"].__file__) == target / "record.py"
        tape, check = existing["load"]()
    finally:
        sys.path.pop(0)
        sys.modules.pop("record", None)
    assert check["missing_bars"] == 0 and check["checked_later_pairs"] == 28
    assert tuple(s.removesuffix("USDT") for s in check["symbols"]) == names
    return {s: [(t, D(str(tape.bar(s + "USDT", t // H)[3]))) for t in range(LEFT, U, H)]
            for s in names}


def select(screen, names):
    raw = lambda name: pin(LAB / name, PINS[name])
    source = json.loads(raw("progress50/source/Choices.json"))
    assert source["files"]["Picks.csv"] == PINS["progress50/source/Picks.csv"]
    rows = csv.reader(StringIO(raw("progress50/source/Picks.csv").decode("ascii")), strict=True)
    assert next(rows) == ["decision", *FEEDS]
    picks = list(rows)
    assert len(picks) == len(DATES) == 1948 and picks[0][1:] == ["", ""]
    for t, (stamp, k, b) in zip(DATES, picks, strict=True):
        assert stamp == iso(t) and all(x in ("", *names) for x in (k, b))
    result = [[iso(d), "", ""] for d in DATES]
    log = []
    summaries = {}
    for j, (feed, load) in enumerate(zip(FEEDS, (kucoin, binance), strict=True), 1):
        book = load(names, raw)
        for s in names:
            assert len(book[s]) == (U - LEFT) // H
            assert all(t == LEFT + i * H and c.is_finite() and c > 0 for i, (t, c) in enumerate(book[s]))
        for index, d in enumerate(DATES):
            nominee = picks[index][j]
            if not nominee:
                continue
            offset = (d - LEFT) // H
            assert offset >= 169
            history = {s: book[s][offset - 169:offset] for s in names}
            choice, count = screen(nominee, d, history)
            result[index][j] = choice
            log.append((iso(d), feed, nominee, count, int(bool(choice))))
        del book
        for window, start in (("full", L), ("restart", R)):
            part = [r for r in log if r[1] == feed and r[0] >= iso(start)]
            assert len(part) == source["overlap"][window][feed]
            accepted = sum(r[-1] for r in part)
            dates = (U - start) // (6 * H)
            summaries[feed + "|" + window] = dict(
                reviews=dates, blank=dates - len(part), tested=len(part), retained=accepted,
                rejected=len(part) - accepted, peers=Counter(r[3] for r in part))
    log.sort(key=lambda r: (r[0], FEEDS.index(r[1])))
    return {"Choices.csv": table(("decision", *FEEDS), result),
            "Peers.csv": table(("decision", "feed", "symbol", "peers", "retained"), log)}, summaries


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    command, *args = sys.argv[1:]
    pin(HERE.parent / "Plan.md", PLAN)
    pin(HERE / "gate.py", GATE)
    gate = runpy.run_path(str(HERE / "gate.py"))
    arguments = gate["screen"], gate["SYMBOLS"]
    tests = test(*arguments)
    freeze = pack(dict(plan=PLAN, gate=GATE, schedule=sha256(Path(__file__).read_bytes()).hexdigest(),
                       source=PINS, synthetic=tests))
    if command == "freeze" and not args:
        print("Synthetic checks", tests)
        save("Freeze.json", freeze)
    elif command == "select" and len(args) == 1:
        assert pin(HERE / "Freeze.json", args[0]) == freeze
        files, counts = select(*arguments)
        output = {name: save(name, buf) for name, buf in files.items()}
        save("Receipt.json", pack(dict(freeze=args[0], files=output, counts=counts)))
        print(counts)
    else:
        raise SystemExit("freeze, then select <freeze hash> after release")
