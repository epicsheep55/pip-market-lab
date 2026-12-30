"""All data, paths, HTTP responses, clocks and collection writes are synthetic.

The independent parser is verify.py. Small source subsets from the pinned old
and revised loaders are exercised as a second, separate test target.
"""
import ast
import calendar
import contextlib
import csv
from decimal import Decimal
import io
import re
import sys
from pathlib import Path
from types import SimpleNamespace
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify as v

OLD = "206845b73d1f333ac607f5b202cc1b60260e56f5e5dd6a8b0e43f94ea5f050f1"
OLD_TEST = "ff1fc5fecff224ee8a1a0aa34c8f10ddd3e74c175c8ea37e72342ceb841477bb"
ARCHIVE = v.SOURCE
VLAB = Path("virtual") / "work" / "pip-lab-v1"
CHECKS = []
S, M = "TAOUSDT", "2026-08"


def guard(event, args):
    if event.startswith("socket."):
        raise AssertionError("socket denied")
    if event == "open" and isinstance(args[0], (str, bytes)):
        name = str(args[0]).lower().replace("\\", "/")
        if name.endswith((".zip", ".checksum", ".bin", ".csv", ".jsonl")) or any(
                e in name for e in ("manifest.json", "freeze.json", "started.json", "release.json", "/archive/")):
            raise AssertionError("archive path denied")


def check(name, test):
    if not test:
        raise AssertionError(name)
    CHECKS.append(name)


def refuse(name, operation, message=None):
    try:
        operation()
    except (v.Failure, ValueError, zipfile.BadZipFile) as exc:
        check(name, message is None or message in str(exc))
    else:
        raise AssertionError("accepted " + name)


def tokens(i, month=M):
    us = v.clock(month) + i * v.US_HOUR
    return [str(us), "2", "3", "1.1", "2.2", "80", str(us + v.US_HOUR - 1), "170", "3", "70", "150", "0"]


def sample(s=S, m=M, replace=None, cut=0, extra=b"", other_name=None, second=False,
           compression=zipfile.ZIP_DEFLATED, crlf=False, force=None):
    name = v.expected(s, m)["file"]
    if force is not None:
        body = force
    else:
        start = v.clock(m)
        count = v.MONTHS[m] - cut
        lines = []
        for i in range(count):
            us = start + v.US_HOUR * i
            line = f"{us},2,3,1.1,2.2,80,{us+v.US_HOUR-1},170,3,70,150,0"
            if replace is not None and i in replace:
                line = ",".join(replace[i])
            lines.append(line)
        eol = "\r\n" if crlf else "\n"
        body = (eol.join(lines) + eol).encode("ascii") + extra
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w") as z:
        member = zipfile.ZipInfo(other_name or name[:-4] + ".csv", (2020, 1, 1, 0, 0, 0))
        member.compress_type = compression
        z.writestr(member, body)
        if second:
            z.writestr(zipfile.ZipInfo("second.csv", (2020, 1, 1, 0, 0, 0)), b"extra")
    raw = buffer.getvalue()
    return raw, (v.digest(raw) + "  " + name + "\n").encode()


def modified(**items):
    r = tokens(0)
    for key, val in items.items():
        r[int(key[1:])] = val
    return r


def parse_probe():
    valid = sample()
    detail, report = v.inspect(S, M, *valid)
    check("first microsecond and final inclusive close", report["first_open_us"] == 1785542400000000 and
          report["last_close_us"] == v.clock("2026-09") - 1 and detail["bars"] == 744)
    check("stored CRLF file", v.inspect(S, M, *sample(compression=zipfile.ZIP_STORED, crlf=True))[0]["bars"] == 744)
    check("leap-free 122 days", sum(v.MONTHS.values()) == 122 * 24 and
          v.clock("2026-11") + 720 * v.US_HOUR == 1796083200000000)
    for s, m in (("SOLUSDC", M), (S, "2026-07"), ("BTCUSDT", "2026-12")):
        refuse(f"scope {s}:{m}", lambda: v.expected(s, m), "scope")
    raw, side = valid
    for name, payload, checksum in (
        ("wrong digest", raw, b"0"*64 + side[64:]),
        ("wrong sidecar filename", raw, side.replace(b"TAO", b"ZEC")),
        ("second sidecar", raw, side + side),
        ("oversized checksum", raw, side.ljust(257)),
        ("oversized ZIP", raw.ljust(250001, b"0"), side),
        ("empty ZIP", b"", side),
        ("truncated ZIP with matching digest", raw[:-32], v.digest(raw[:-32]).encode() + side[64:])):
        refuse(name, lambda: v.inspect(S, M, payload, checksum))
    for key, settings in (
        ("member path", {"other_name": "../TAOUSDT-1h-2026-08.csv"}),
        ("other symbol", {"other_name": "ZECUSDT-1h-2026-08.csv"}),
        ("two members", {"second": True}), ("compressed oversize", {"force": b"1" * 350001}),
        ("empty CSV", {"force": b""}), ("non-ASCII", {"force": b"\xff\n" * 744}),
        ("wrong compression", {"compression": zipfile.ZIP_BZIP2}),
        ("last hour missing", {"cut": 1}), ("extra hour", {"cut": -1}),
        ("duplicate replaces hole", {"replace": {200: tokens(199)}}),
        ("out of order", {"replace": {0: tokens(1), 1: tokens(0)}}),
        ("previous month", {"replace": {0: tokens(-1)}}), ("next month", {"replace": {0: tokens(744)}})):
        refuse(key, lambda: v.inspect(S, M, *sample(**settings)))
    us = v.clock(M)
    for label, row in (
        ("missing field", tokens(0)[:-1]), ("header", ["date"] * 12),
        ("millisecond archive", modified(v0=str(us//1000), v6=str((us+v.US_HOUR)//1000-1))),
        ("1us opening offset", modified(v0=str(us+1))),
        ("1us short close", modified(v6=str(us+v.US_HOUR-2))),
        ("exclusive close", modified(v6=str(us+v.US_HOUR))),
        ("zero trades", modified(v8="0")), ("fractional trades", modified(v8="3.0")),
        ("empty base", modified(v5="0", v9="0")), ("empty quote", modified(v7="0", v10="0")),
        ("zero price", modified(v3="0")), ("low exceeds open", modified(v3="2.1")),
        ("high below close", modified(v2="2.1")), ("NaN", modified(v1="NaN")),
        ("infinite", modified(v7="inf")), ("too many decimals", modified(v1="2.000000000000000")),
        ("negative buy", modified(v9="-1")), ("taker base exceeds total", modified(v9="81")),
        ("taker quote exceeds total", modified(v10="171")), ("total quote below", modified(v7="80", v10="70")),
        ("total quote above", modified(v7="300")), ("bad buy notional", modified(v10="1")),
        ("invalid original residual", modified(v9="79", v10="159")), ("zero buy contradicted", modified(v9="0", v10="1")),
        ("malformed unused field", modified(v11="0e0"))):
        refuse(label, lambda: v.inspect(S, M, *sample(replace={0: row})))
    # With price=1, taker base=3, total=10 the lower bound is
    # .999*(3-1e-8)-1e-8. The upper endpoint is 1.001*(3+1e-8)+1e-8.
    for q, accepted in (("2.99699998001000", True), ("2.99699998000999", False),
                        ("3.00300002001000", True), ("3.00300002001001", False)):
        z = modified(v1="1", v2="1", v3="1", v4="1", v5="10", v7="10", v9="3", v10=q)
        name = "split precision " + q
        if accepted:
            check(name, v.inspect(S, M, *sample(replace={0: z}))[1]["buy_uses_dust"] == 1)
        else:
            refuse(name, lambda: v.inspect(S, M, *sample(replace={0: z})), "buy notional")
    check("dust allowance", v.inspect(S, M, *sample(replace={
        0: modified(v9="0", v10="0.00000001"), 1: ["1785546000000000", "2", "3", "1.1", "2.2", "80",
                                                  "1785549599999999", "170", "3", "80", "169.99999999", "0"]}))[1]
          ["residual_uses_dust"] == 1)
    refuse("duplicate receipt JSON key", lambda: v.unique_json(b'{"a":1,"a":1}'))


def target(original=False):
    """Only selected pure functions and the two mocked acquisition entry points."""
    folder = ARCHIVE / "Before-split-check" if original else ARCHIVE
    source = v.local_bytes(folder / "checked.py", 64000, OLD if original else v.LOADER)
    tree = ast.parse(source)
    methods = {"require", "label", "local", "rows", "Reader", "collect"}
    declarations = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in methods]
    constants = [n for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1 and
                 getattr(n.targets[0], "id", "") in {"HOST", "ARCHIVE", "SYMS", "MONTHS"}]
    space = dict(LAB=VLAB, sha=v.digest, re=re, io=io, zipfile=zipfile, calendar=calendar, csv=csv, Decimal=Decimal)
    exec(compile(ast.Module(body=constants + declarations, type_ignores=[]), "<pinned synthetic target>", "exec"),
         space)
    return space


def contrast():
    old, new = target(True), target()
    v.local_bytes(ARCHIVE / "Before-split-check" / "test_checked.py", 64000, OLD_TEST)
    for label, row in (("original", modified(v9="79", v10="159")), ("impossible buy", modified(v10="1"))):
        args = sample(replace={0: row})
        check(label + " accepted by original", old["rows"](S, M, *args)["bars"] == 744)
        refuse(label + " rejected by revised", lambda: new["rows"](S, M, *args), "volume")
    check("corrected residual", new["rows"](S, M, *sample())["bars"] == 744)
    check("same old basename", old["local"]("SOLUSDT").name == old["local"]("BNBUSDT").name)
    check("new paths distinct", new["local"]("SOLUSDT") != new["local"]("BNBUSDT"))


class Stop(Exception):
    pass


def mock_collection(files, failure=None):
    """Memory-only collection. No sockets, real paths or production state."""
    x = target()
    stored, remote, traces = {}, {}, []
    t = [0.0]
    responses = {}
    for ref in v.schedule():
        for i, suffix in ((0, ""), (1, ".CHECKSUM")):
            k = ref["file"] + suffix
            if ref["symbol"] in v.ORIGIN:
                remote[VLAB.parent / ref["origin"] / k] = files[ref["file"]][i]
            else:
                responses[ref["archive"].split(v.HOST)[1] + suffix] = files[ref["file"]][i]

    class Place:
        def __truediv__(self, key):
            return SimpleNamespace(exists=lambda: key in stored)

    class FakeHTTP:
        def __init__(self, host, timeout):
            if host != v.HOST or timeout != 17:
                raise AssertionError("host")

        def request(self, verb, path, headers):
            if verb != "GET" or path not in responses or set(headers) != {"Connection", "Accept-Encoding", "User-Agent"}:
                raise AssertionError("route")
            self.response = responses[path]
            traces.append((path, t[0]))

        def getresponse(self):
            answer = b"invalid" if failure == "malformed" else self.response
            return SimpleNamespace(status=failure if type(failure) is int else 200, read=lambda n: answer[:n])

        def close(self):
            pass

    def prior(path, bound):
        if failure == "missing local":
            raise ValueError("file")
        return remote[path]

    def terminate(status):
        raise Stop(status)

    def store(name, b):
        # The actual write serializes immediately. Keep a snapshot of objects.
        stored[name] = v.unique_json(v.canon(b)) if isinstance(b, dict) else b
        return "synthetic"

    x.update(HERE=Place(), seals=lambda token: token, raw=prior, put=store, write=store,
             now=lambda: "2026-01-01T00:00:00+00:00" if not t[0] else "2026-01-01T00:00:18+00:00",
             time=SimpleNamespace(monotonic=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s)),
             http=SimpleNamespace(client=SimpleNamespace(HTTPSConnection=FakeHTTP)), sys=SimpleNamespace(exit=terminate))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            x["collect"]("pinned-test")
    except Stop as exc:
        if exc.args != (2,) or failure is None:
            raise AssertionError("unexpected mocked stop") from None
    # Simulate immediate repeat. Before any pull, the collector must fail.
    refuse("one-shot guard " + str(failure), lambda: x["collect"]("pinned-test"), "already started")
    return stored, traces


def simulate():
    files, records = {}, []
    for ref in v.schedule():
        pair = sample(ref["symbol"], ref["month"])
        files[ref["file"]] = pair
        records.append(v.inspect(ref["symbol"], ref["month"], *pair)[0])
    stored, calls = mock_collection(files)
    rec = stored["Manifest.json"]
    check("28 source records match", rec["sources"] == records)
    check("all simulated copies agree", all(stored[k] == b and stored[k + ".CHECKSUM"] == side
                                            for k, (b, side) in files.items()))
    routes = [i["archive"].split(v.HOST)[1] + ext for i in v.schedule()
              if i["symbol"] not in v.ORIGIN for ext in (".CHECKSUM", "")]
    check("16 exact requests", [path for path, _ in calls] == routes and len(calls) == 16)
    check("clock spacing", all(right[1] - left[1] >= 1.0 for left, right in zip(calls, calls[1:])))
    v.envelope(rec, stored["Started.json"], {"freeze": "pinned-test"})
    check("20496 exact UTC hours", rec["hours"] == 20496)
    for name, value in (("hours", 20495), ("requests", 15), ("complete", False), ("end", rec["start"]),
                        ("sources", records[1:]), ("sources", [records[1]] + records[1:]),
                        ("sources", [dict(records[0], origin="archive")] + records[1:]),
                        ("sources", [dict(records[0], inactive=1)] + records[1:])):
        reject = dict(rec, **{name: value})
        refuse("manifest " + name + " #" + str(len(CHECKS)), lambda:
               v.envelope(reject, stored["Started.json"], {"freeze": "pinned-test"}))
    for status in ("missing local", 301, 403, 404, 429, "malformed"):
        stopped, trace = mock_collection(files, status)
        problem = stopped["Manifest.json"]
        check(f"stop at {status}", len(trace) == (0 if status == "missing local" else 1) and
              not problem["complete"] and problem["error"] is not None and "Started.json" in stopped)
    return dict(ordered_records=len(records), hours=rec["hours"], modeled_calls=len(calls),
                minimum_simulated_spacing_seconds=round(min(b[1]-a[1] for a, b in zip(calls, calls[1:])), 3),
                order=routes)


if __name__ == "__main__":
    v.need(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and
           sys.flags.dont_write_bytecode and sys.argv[1:] in ([], ["--record"]), "mode")
    sys.addaudithook(guard)
    v.check_source_code()
    parse_probe()
    contrast()
    simulation = simulate()
    summary = dict(status="synthetic only", original=OLD, original_test=OLD_TEST, revised=v.LOADER,
                   revised_test=v.TEST, plan=v.PLAN, tests=CHECKS, passed=len(CHECKS), mock=simulation,
                   script=v.digest(Path(__file__).read_bytes()),
                   verifier=v.digest((HERE / "verify.py").read_bytes()),
                   price_files_opened=0, network_requests=0)
    data = v.canon(summary)
    target_file = HERE / "Synthetic.json"
    if sys.argv[1:]:
        with target_file.open("xb") as out:
            out.write(data)
    v.need(target_file.read_bytes() == data, "snapshot differs")
    print("Synthetic PASS", len(CHECKS), v.digest(data))
