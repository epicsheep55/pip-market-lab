"""Build one immutable admission calendar and a paired observation ledger."""
from collections import Counter
import csv
from datetime import datetime, UTC
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PINS = {
    "ideas/round31/Plan.md": "2e94042079d88e30b465b362bd9241fdaf4f9f91bff15e10e6bc14633bfa1c4e",
    "source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "source/Picks.csv": "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "robustness/round29/Prices.json": "9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42",
    "robustness/round29/Opportunities.csv": "058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
}
FEEDS = ("kucoin", "binance")
HOUR = 3600
L, R, U = (int(datetime(y, m, 1, tzinfo=UTC).timestamp()) // HOUR
           for y, m in ((2025, 8), (2026, 8), (2026, 12)))


def utc(h):
    return datetime.fromtimestamp(h * HOUR, UTC).strftime("%Y-%m-%dT%H:%MZ")


def hour(stamp):
    dt = datetime.fromisoformat(stamp)
    assert dt.tzinfo is not None and not dt.utcoffset() and not (dt.minute or dt.second or dt.microsecond)
    return int(dt.timestamp()) // HOUR


def raw(name):
    path = ROOT / name
    assert path.resolve() == path and path.is_file()
    blob = path.read_bytes()
    assert sha256(blob).hexdigest() == PINS[name], name
    return blob


def table(name, header):
    reader = csv.DictReader(StringIO(raw(name).decode("ascii")), strict=True)
    assert reader.fieldnames == header.split()
    for r in reader:
        assert None not in r and None not in r.values()
        yield r


def packed(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("ascii")


def encode(header, rows):
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header.split())
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


def save(name, data):
    file = HERE / name
    with file.open("xb") as f:
        f.write(data)
    assert file.read_bytes() == data
    digest = sha256(data).hexdigest()
    print(name, digest)
    return digest


def metadata():
    raw("ideas/round31/Plan.md")
    picks = json.loads(raw("source/Choices.json"))
    prices = json.loads(raw("robustness/round29/Prices.json"))
    assert picks["files"]["Picks.csv"] == PINS["source/Picks.csv"]
    assert prices["inputs"]["source/Choices.json"] == PINS["source/Choices.json"]
    assert prices["table"] == PINS["robustness/round29/Opportunities.csv"]
    assert D(prices["cap"]) == D(".62") and prices["missing"] == prices["unresolved"] == 0
    return picks, prices


def read_inputs(gate):
    picks, prices = metadata()
    original = {feed: {} for feed in FEEDS}
    expected = set()
    nominations = table("source/Picks.csv", "decision kucoin binance")
    for t, row in zip(range(L, U, 6), nominations, strict=True):
        assert row["decision"] == utc(t)
        for feed in FEEDS:
            s = row[feed]
            assert s in ("", *gate["SYMS"])
            original[feed][t] = s
            if s:
                expected.update((feed, t, s, fee) for fee in gate["MICROS"])
    assert len(expected) == prices["size"]
    statuses = Counter()
    offers = {feed: {} for feed in FEEDS}
    columns = "feed micro decision symbol status entry exit reason units buy sell debit credit net gross origin"
    for r in table("robustness/round29/Opportunities.csv", columns):
        f, d, s, m, flag = r["feed"], hour(r["decision"]), r["symbol"], int(r["micro"]), r["status"]
        key = f, d, s, m
        assert key in expected and flag in ("ok", "open", "close"), key
        expected.remove(key)
        statuses[flag] += 1
        record = {"status": flag}
        if flag == "ok":
            e, x = hour(r["entry"]), hour(r["exit"])
            assert e == d + 1 and e <= x <= d + 25 and r["reason"] in ("stop", "time")
            assert (r["reason"] == "time") == (x == d + 25)
            u, debit, credit, net = map(D, (r["units"], r["debit"], r["credit"], r["net"]))
            assert all(q.is_finite() for q in (u, debit, credit, net))
            assert u > 0 and D(".42") < debit <= D(".62") and credit > 0 and net == credit - debit
            record.update(exit=x, net=net)
        offers[f][d, s, m] = record
    assert not expected and statuses == prices["statuses"]
    return original, offers, picks, statuses


def derive(gate):
    originals, offers, pins, statuses = read_inputs(gate)
    appointments = []
    retained = []
    counts = {}
    for window, start in (("full", L), ("restart", R)):
        clocks = range(start, U, 6)
        assert len(clocks) == pins["overlap"][window]["dates"]
        accepted = {}
        for feed in FEEDS:
            reviews = [(t, originals[feed][t]) for t in clocks]
            choices, ledger = gate["evaluate"](reviews, offers[feed], U)
            assert list(choices) == list(clocks)
            assert len(ledger) == pins["overlap"][window][feed]
            assert [(r[0], r[1]) for r in ledger] == [(d, s) for d, s in reviews if s]
            for d, s, n, a, b, keep, observe in ledger:
                assert keep == int(n > 0 and min(a, b) > 0)
                assert choices[d] == (s if keep else "")
                assert n or a == b == 0
                appointments.append((window, feed, utc(d), s, n, format(a, "f"), format(b, "f"), keep, observe))
            accepted[feed] = choices
            counts[window + "|" + feed] = dict(
                dates=len(clocks), original=len(ledger), visible=sum(r[2] > 0 for r in ledger),
                kept=sum(r[5] for r in ledger), observe=Counter(r[-1] for r in ledger))
        retained.extend((window, utc(d), *(accepted[f][d] for f in FEEDS)) for d in clocks)
    assert len(retained) == 2436 and len(appointments) == 2197
    return {
        "Choices.csv": encode("window decision kucoin binance", retained),
        "Ledger.csv": encode("window feed decision symbol count base extra keep observe", appointments)
    }, counts, statuses


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
    assert sys.flags.isolated and sys.flags.no_site
    action, *args = sys.argv[1:]
    metadata()
    scripts = {name: sha256((HERE / name).read_bytes()).hexdigest()
               for name in ("gate.py", "test.py", "prepare.py")}
    gate = runpy.run_path(str(HERE / "gate.py"))
    tests = runpy.run_path(str(HERE / "test.py"))["check"](gate["evaluate"])
    seal = packed(dict(inputs=PINS, programs=scripts, synthetic=tests))
    if action == "freeze" and not args:
        print(tests, "synthetic checks passed")
        save("Freeze.json", seal)
    elif action == "select" and len(args) == 1:
        assert (HERE / "Freeze.json").read_bytes() == seal and sha256(seal).hexdigest() == args[0]
        with localcontext() as ctx:
            ctx.prec = 80
            data, counts, statuses = derive(gate)
        output = {n: save(n, blob) for n, blob in data.items()}
        save("Receipt.json", packed(dict(freeze=args[0], files=output, counts=counts, appointments=statuses)))
        print(counts)
    else:
        raise SystemExit("freeze, then select <freeze hash> after release")
