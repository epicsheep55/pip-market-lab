"""PIP-421. Offline reproduction, differential checks and discrete counts."""
import ast
import csv
import hashlib
import io
import json
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
P = HERE.parents[1]
H = {}


def load(path, pin=None):
    target = P / path
    assert target.resolve() == target and target.is_file()
    raw = target.read_bytes()
    H[path] = hashlib.sha256(raw).hexdigest()
    assert not pin or H[path] == pin
    return raw


def source_rules():
    """Compile only the three pinned comparisons and the two integer parsers."""
    old = ast.parse(load("steps/screen/strict/data/entry_quotes.py",
        "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496"))
    floor = ast.parse(load("execution/round55/disposition.py",
        "52ec72667f6b5dc4d5933eafe050e73840a0c2f279bbc04292fcc126857281a1"))
    bridge = ast.parse(load("execution/round57/adapter.py",
        "b3b7a65f55a0419829fcdcab73f38f8fc5d854da06fc922939f4469500a0ef83"))
    [prior] = [s.test for s in ast.walk(old) if isinstance(s, ast.If) and s.lineno == 389]
    [limit] = [s for s in ast.walk(floor) if isinstance(s, ast.Compare)
               and s.lineno == 75 and len(s.ops) == 2]
    [reported] = [s for s in ast.walk(bridge) if isinstance(s, ast.Compare) and s.lineno == 108]
    [ask] = [s.value.value for s in old.body if isinstance(s, ast.Assign)
             and any(getattr(k, "id", "") == "_SLIP" for k in s.targets)]
    assert ask == 74
    env = dict(Unavailable=ValueError, U64=2**64, re=__import__("re"))
    for tree, names, key in ((old, {"_raw"}, "prior_raw"), (floor, {"_positive", "_raw"}, "next_raw")):
        selected = [s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name in names]
        assert len(selected) == len(names)
        exec(compile(ast.Module(body=selected, type_ignores=[]), "<pinned parsers>", "exec"), env)
        env[key] = env["_raw"]
    src = (f"def old_ok(out,minimum,bps): return not ({ast.unparse(prior)})\n"
           f"def floor_ok(expected,minimum): return {ast.unparse(limit)}\n"
           f"def rate_ok(q,event): return {ast.unparse(reported)}\n")
    exec(src, env)
    return env


def check_pairs(q, env):
    Q, issues, parse = (q[k] for k in ("QuoteNumbers", "pair_issues", "parse_units"))
    u = q["U64_MAX"]
    class Imposter(str):
        pass
    bad = [None, False, True, 1, 0, -1, 1.0, [], {}, b"1", "", " 1", "1 ", "0", "00", "01",
           "-1", "+1", "1\n", "1.0", "1e0", "1_000", "\u0661", "\uff11", "1\x00", "9"*9000, str(u+1), Imposter("1")]
    a = Q("500000", "10001", "9927", 74)
    z = Q("9927", "500000", "496300", 74)
    assert issues(a, z) == ()
    for raw in [*bad, "1", str(u), "500000"]:
        try:
            actual = env["prior_raw"](raw)
        except ValueError:
            actual = None
        assert actual == env["next_raw"](raw) == parse(raw)
    for raw in bad:
        assert parse(raw) is None
        for name in Q._fields[:3]:
            assert issues(a._replace(**{name:raw}), z) and issues(a, z._replace(**{name:raw}))
    for rate in [None, True, False, 1., "74", -1, 75, 76, 2**64, [], {}]:
        assert issues(a._replace(reported_bps=rate), z) and issues(a, z._replace(reported_bps=rate))
    for bogus in [None, {}, list(a), tuple(a), a._asdict()]:
        assert issues(bogus, z) and issues(a, bogus)
    count = combinations = 0
    for principal in ("500000", "500001"):
        for buy_min in ("9925", "9926", "9927", "9928"):
            for rate in (73, 74, 75):
                for lot in ("9926", "9927", "9928"):
                    for back in ("496299", "496300", "496301", "496350"):
                        for sale_rate in (73, 74, 75):
                            combinations += 1
                            b = Q(principal, "10001", buy_min, rate)
                            s = Q(lot, "500000", back, sale_rate)
                            def agrees(leg):
                                incoming, out, low = map(int, leg[:3])
                                return (env["old_ok"](out, low, leg.reported_bps)
                                        and env["floor_ok"](out, low)
                                        and env["rate_ok"]({"slippageBps":leg.reported_bps}, {"slip_bps":74}))
                            expected = agrees(b) and agrees(s) and principal == "500000" and buy_min == lot
                            assert (not issues(b, s)) == expected
                            count += int(expected)
    assert issues(a._replace(minimum="9926"), z._replace(units_in="9926")) == ("buy_minimum",)
    assert combinations == 864 and count == 6
    return dict(malformed_units=len(bad), constructed_pairs=combinations, consistent_pairs=count)


def saved(q):
    load("execution/round57/recheck.py",
        "d3b56f7b77f3e9eb663cb576c62b755af1a4f40a9b48a01028b9e9c297e28f13")
    api = runpy.run_path(str(P / "execution/round57/recheck.py"))
    pins = json.loads(api["prior"]("Pins.json"))
    Q = q["QuoteNumbers"]
    total = matches = 0
    for name, trace, _ in api["FACTORY"]["examples"]():
        for row in api["isolated"](trace, pins[name]):
            if not row["kept"]:
                continue
            assert row["body_ok"] and not row["admissible"]
            amt, facts = row["amounts"], row["facts"]
            expected, rates = facts["output_raw"], facts["reported_bps"]
            b = Q(amt["principal"], expected[0], amt["units"], rates[0])
            s = Q(amt["units"], expected[1], amt["back"], rates[1])
            matches += int(q["pair_issues"](b, s) == ())
            total += 1
    assert matches == total == 13
    return dict(retained=total, unchanged=matches, price_evidence=0)


def census(q, env):
    same, old, floor, reported = (q["meets_both"], env["old_ok"], env["floor_ok"], env["rate_ok"])
    rows = []
    checked = 0
    N = 2**64 - 1
    top = range(N-9999, N+1)
    for b in range(76):
        rate = reported({"slippageBps":b}, {"slip_bps":74})
        assert rate == (b <= 74)
        prior = tight = both = rate_only = 0
        for out in range(1, 20001):
            # All possible integer minima within less than one unit and two neighbors.
            num = (10000-b)*out
            for minimum in range(num//10000 - 1, (num+9999)//10000 + 2):
                p = 0 < minimum <= N and old(out, minimum, b)
                t = p and floor(out, minimum)
                assert same(out, minimum, b) == (t and rate)
                prior += p
                tight += t
                both += t and rate
                rate_only += p and rate
                checked += 1
        rows.append([b, prior, tight, both, rate_only])
    assert old(1,1,75) and floor(1,1) and not same(1,1,75)
    assert old(10001,9926,74) and not same(10001,9926,74) and same(10001,9927,74)
    oracle = load("execution/round58/Counts.csv",
        "cd4b2ab856b859e06deb16291aed41823a9ccb4dd9fee1c3d316029d8b5e3be0")
    assert rows == [list(map(int, row)) for row in list(csv.reader(io.StringIO(oracle.decode("ascii"))))[1:]]
    # At 74 bp only the ceiling can meet the new floor. The prior lower
    # candidate disappears when exact or when its remainder exceeds out.
    lost = sum(out*9926 % 10000 > out for out in range(1,10000))
    for start in (1, 10001, top.start):
        prior = tight = 0
        for out in range(start, start+10000):
            base = out*9926//10000
            for minimum in range(base-1, base+3):
                p = 0 < minimum <= N and old(out, minimum, 74)
                t = p and floor(out, minimum)
                assert t == same(out, minimum, 74) == (minimum == (out*9926+9999)//10000)
                prior += p
                tight += t
        assert prior == 20000 - 2 - (lost if start == 1 else 0) and tight == 10000
    assert not same(N+1, N+1, 0) and not same(N,N+1,0) and same(N,N,0)
    return dict(outputs_per_rate=20000, rates=76, checked_including_neighbors=checked,
                totals=[sum(v) for v in list(zip(*rows))[1:]], b74=rows[74], b75=rows[75],
                prior_74_all=str(2*N-N//5000-lost), both_74_all=str(N), small_rejections=lost)


def verify():
    load("steps/threshold/Plan.md","737e5771deb1d3b4a27131786301285c469e65b4f86c9d95ff13c1dbcb97a35a")
    load("steps/threshold/quantity.py")
    load("steps/threshold/audit.py")
    load("execution/round58/Note.md")
    q = runpy.run_path(str(HERE / "quantity.py"))
    env = source_rules()
    return dict(controls=check_pairs(q,env), saved=saved(q), counts=census(q,env), inputs=H,
                live_authority=False, step_credit=0, verified_trades=0)


if __name__ == "__main__":
    assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.flags.dont_write_bytecode
    assert sys.version_info[:2] == (3,12) and sys.argv[1:] in (["save"], ["verify"])
    r = verify()
    raw = (json.dumps(r, indent=2, sort_keys=True)+"\n").encode("utf-8")
    target = HERE / "Audit.json"
    if sys.argv[1] == "save":
        with target.open("xb") as f:
            f.write(raw)
    assert target.read_bytes() == raw
    print(r["counts"], r["controls"], r["saved"], hashlib.sha256(raw).hexdigest())
