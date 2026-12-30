"""Earlier pre-score sample. Read only a pinned price archive and frozen code."""
import ast
import builtins
import csv
from datetime import UTC, datetime
import hashlib
import io
import json
from math import isfinite, sqrt
from pathlib import Path
from statistics import fmean
import struct
import sys


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
LAB = PROJECT.parent
ASSETS = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
ALLOWED = ("abs all any bool dict enumerate float int len list max min range round "
           "set sorted str sum tuple zip").split()
BAR = struct.Struct("<7d")
HOUR = 3600
FIRST = int(datetime(2024, 7, 8, tzinfo=UTC).timestamp())
CLOCKS = tuple(range(0, 1501, 100))


def checked(path, pin):
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == pin, path.name
    return path


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%MZ")


def methods():
    freeze = json.loads(checked(PROJECT/"Freeze.json",
        "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2").read_bytes())
    rules = {}
    for name, digest in sorted(freeze["rules"].items()):
        if not name.startswith("ideas/"):
            continue
        path = checked(PROJECT/name/"rule.py", digest)
        tree = ast.parse(path.read_bytes())
        fn, = tree.body
        assert isinstance(fn, ast.FunctionDef) and fn.name == "choose"
        assert ast.unparse(fn.args) == "history, original" and not fn.decorator_list
        for node in ast.walk(tree):
            assert not isinstance(node, (ast.Import, ast.ImportFrom, ast.Attribute,
                                         ast.Global, ast.Nonlocal, ast.Lambda))
            if isinstance(node, ast.Call):
                assert isinstance(node.func, ast.Name) and node.func.id in ALLOWED
            if isinstance(node, ast.Name):
                assert node.id != "original"
        space = {"__builtins__": {k: getattr(builtins, k) for k in ALLOWED}}
        exec(compile(tree, str(path), "exec"), space)
        rules[name] = space["choose"]
    assert len(rules) == 8
    source = checked(LAB/"teams/quantity_hold/replay.py",
        "361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4")
    tree = ast.parse(source.read_bytes())
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name in ("features", "rank")]
    assert len(tree.body) == 2
    scope = {"fmean": fmean, "sqrt": sqrt}
    exec(compile(tree, str(source), "exec"), scope)
    return rules, scope["features"], scope["rank"]


def read_week(archive, meta, d):
    offset = (d - meta["start"]) // HOUR - 168
    assert 0 <= offset and offset + 168 <= meta["hours"]
    assert meta["start"] + (offset + 168) * HOUR == d
    result = {}
    for j, name in enumerate(ASSETS):
        archive.seek((j * meta["hours"] + offset) * BAR.size)
        week = archive.read(168 * BAR.size)
        assert len(week) == 168 * BAR.size
        result[name] = tuple((meta["start"] + (offset + h) * HOUR, row[3])
                             for h, row in enumerate(BAR.iter_unpack(week)))
    return result


def prior(records, d):
    if tuple(records) != ASSETS or (d - FIRST) % (6 * HOUR):
        raise ValueError("universe or clock")
    history = {}
    for name, values in records.items():
        if len(values) != 168:
            raise ValueError("incomplete week")
        for i, (t, price) in enumerate(values):
            if t != d + (i-168) * HOUR:
                raise ValueError("wrong or missing hour")
            if type(price) is not float or not isfinite(price) or price <= 0:
                raise ValueError("invalid close")
        history[name] = tuple(p for t, p in values)
    return history


class Guard(tuple):
    def __getitem__(self, k):
        if isinstance(k, slice):
            assert all(i is None or -168 <= i <= 168 for i in (k.start, k.stop))
        else:
            assert -168 <= k < 168
        return super().__getitem__(k)


def bad_inputs(records, d):
    yield records, d + HOUR
    for symbol, week in records.items():
        yield {k: v for k, v in records.items() if k != symbol}, d
        yield {**records, symbol: week[1:]}, d
        yield {**records, symbol: week + ((d, 1.),)}, d
        yield {**records, symbol: week[:-1] + (week[-2],)}, d
        yield {**records, symbol: week[:-1] + ((d, 1.),)}, d
        for bad in (0., -1., float("nan"), float("inf")):
            yield {**records, symbol: week[:-1] + ((d-HOUR, bad),)}, d


def sample():
    selectors, features, rank = methods()
    meta = json.loads(checked(LAB/"inputs/majors.json",
        "1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32").read_bytes())
    assert tuple(meta["symbols"]) == tuple(k+"USDT" for k in ASSETS)
    assert meta["bar"].split()[3] == "close" and meta["start"] == FIRST - 168 * HOUR
    path = checked(LAB/"inputs/majors.bin", meta["sha"])
    assert path.stat().st_size == 7 * meta["hours"] * BAR.size
    picks, windows = [], []
    rejected = 0
    with path.open("rb") as data:
        for i in CLOCKS:
            d = FIRST + i * 6 * HOUR
            records = read_week(data, meta, d)
            history = prior(records, d)
            original = rank({k: features(history[k]) for k in ASSETS})[0]
            digest = hashlib.sha256(b"".join(struct.pack("<168d", *history[k]) for k in ASSETS))
            windows.append(dict(index=i, decision_utc=timestamp(d),
                                first_utc=timestamp(d-168*HOUR), last_utc=timestamp(d-HOUR),
                                original=original or "", closes_sha256=digest.hexdigest()))
            for name, fn in selectors.items():
                candidate = fn(history.copy(), original)
                assert candidate in (*ASSETS, None)
                assert fn({k: Guard(v) for k, v in history.items()}, None) == candidate
                picks.append(dict(rule=name, decision_utc=timestamp(d), symbol=candidate or ""))
            for malformed, clock in bad_inputs(records, d):
                try:
                    prior(malformed, clock)
                except ValueError:
                    rejected += 1
                else:
                    raise AssertionError("unverified input accepted")
    assert rejected == 64 * len(CLOCKS)
    assert len(picks) == len({(r["decision_utc"], r["rule"]) for r in picks}) == 128
    print("Rejected", rejected, "malformed histories. Nominations", sum(bool(r["symbol"]) for r in picks))
    return picks, windows


def keep(name, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    blob = buf.getvalue().encode("ascii")
    target = HERE/name
    if sys.argv[1:] == ["--record"]:
        with target.open("xb") as f:
            f.write(blob)
    assert target.read_bytes() == blob
    print(name, len(rows), hashlib.sha256(blob).hexdigest())


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    choices, inputs = sample()
    keep("Sample.csv", choices)
    keep("Windows.csv", inputs)
