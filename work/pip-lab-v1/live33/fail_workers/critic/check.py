"""Isolated PIP trial clock probe. No imports from the app, processes, or I/O clients."""
import ast
from decimal import Decimal
from email.utils import formatdate, parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as Box

TRIAL = Path(__file__).resolve().parents[2] / "operator/trial01"
MARKET = "data/market_checks.py"
MOCK = "tests/test_connected_paths.py"
DIRECT = "tests/test_direct_window.py"
PINS = {
    MARKET: "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24",
    MOCK: "a3b124d65e1deedcb4ff3d0648355bb143e4128910ce408a9464d90388d77931",
    DIRECT: "8016091aed88e2b884cf4e9952ef86acc05b9fa3629f7ab598fa3c7b4e17fdb1",
    "core/pipeline.py": "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
    "agents/risk.py": "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
}
ORIGINAL = "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"
NOW = 2_000_000_000


def need(ok, why):
    if not ok:
        raise AssertionError(why)


def source(label):
    data = (TRIAL / label).read_bytes()
    need(sha256(data).hexdigest() == PINS[label], label)
    return data.decode("utf-8")


def old_source(text):
    # Undo ONLY the reviewed age-of-response change. Require byte equality
    # to the baseline, so the proof remains reproducible after a new build.
    before = text.index("            headers_ns = time.monotonic_ns()")
    after = text.index("                    and 0 <= int(r.headers", before)
    text = text[:before] + '            if not (0 <= int(r.headers.get("age", "0")) <= ttl\n' + text[after:]
    text = text.replace('(date_age := time.time() - parsedate_to_datetime(r.headers["date"]).timestamp())',
                        'time.time() - parsedate_to_datetime(r.headers["date"]).timestamp()')
    before = text.index("            # Age and Date measure")
    after = text.index("        # /order priceImpact", before)
    result = text[:before] + text[after:]
    need(sha256(result.encode()).hexdigest() == ORIGINAL, "baseline not identical")
    return result


def fixture_clock():
    src = source(MOCK)
    parsed = ast.parse(src)
    isolated, = [node for node in ast.walk(parsed) if isinstance(node, ast.FunctionDef)
                 and node.name == "isolate"]
    clock, = [node.value for node in isolated.body if isinstance(node, ast.Assign)
              and getattr(node.targets[0], "id", "") == "clock"]
    need([k.arg for k in clock.keywords] == ["time", "monotonic"], "test clock changed")
    need(any(isinstance(node, ast.For) and "market_checks" in ast.unparse(node.iter)
             and 'patch.object(module, \'time\', clock)' in ast.unparse(node)
             for node in isolated.body), "not applied to market_checks")
    lines = source(DIRECT).splitlines()
    need("parent.isolate(folder)" in lines[176] and "app.live_cycle(feed)" in lines[185] and
         "(10,True,False)" in lines[187], "wrong failing assertion")
    need("await screen(" in source("core/pipeline.py") and
         "if c.contract_safe is not True:" in source("agents/risk.py"), "risk path")
    return compile(ast.Expression(clock), "<test clock>", "eval")


class Context:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class SyntheticClient(Context):
    status_code = 200

    def __init__(self, age, date_age):
        self.headers = {"age": str(age), "date": formatdate(NOW - date_age, usegmt=True)}
        self.body_started = False

    def stream(self, *args, **kwargs):
        self.message = {"id": kwargs["json"]["id"], "jsonrpc": "2.0",
                        "result": {"context": {"slot": 1}, "value": [{}]}}
        return self

    async def aiter_bytes(self, chunk):
        self.body_started = True
        yield json.dumps(self.message).encode()


def compile_reader(text):
    wanted = {"_request", "verify_mints", "_blocked", "Unavailable", "_unique"}
    pieces = [node for node in ast.parse(text).body if getattr(node, "name", "") in wanted]
    need(len(pieces) == len(wanted), "reader functions")
    return compile(ast.Module(body=pieces, type_ignores=[]), "<isolated reader>", "exec")


def probe(program, clock_expression, add_ns, age=0, date_age=0, elapsed=1):
    # Both clocks are artificial. The real event loop and worker clocks are untouched.
    ticks = iter([10_000_000_000, 10_000_000_000 + elapsed])
    raw_clock = Box(monotonic=lambda: 10, monotonic_ns=lambda: next(ticks))
    clock = eval(clock_expression, dict(SimpleNamespace=Box, NOW=NOW, time=raw_clock))
    if add_ns:
        clock.monotonic_ns = raw_clock.monotonic_ns
    response = SyntheticClient(age, date_age)
    endpoint = Box(scheme="https", host="test.invalid", userinfo="", fragment="")
    env = dict(time=clock, Candidate=Box, json=json, Decimal=Decimal, _LIMIT=196608, _COOL={},
               asyncio=Box(timeout=lambda _: Context()), parsedate_to_datetime=parsedate_to_datetime,
               os=Box(urandom=bytes, getenv=lambda _: None), SOLANA="stub", QUOTE="quote",
               httpx=Box(URL=lambda _: endpoint, HTTPError=RuntimeError, InvalidURL=RuntimeError),
               replace=lambda obj, **updates: Box(**(vars(obj) | updates)),
               mint_address=lambda _: True, inspect_mint=lambda *_: Box(program="sample", decimals=6),
               USDC="unit", WSOL="other", TOKEN_PROGRAM="sample", TOKEN_2022="alternate", LABELS={})
    exec(program, env)
    sample = Box(mint="synthetic", quote_mint="unit", token_program="", dex_id="pumpswap",
                 notes=(), contract_safe=True)
    call = env["verify_mints"](response, [sample])
    try:
        call.send(None)
    except StopIteration as done:
        (checked,), state, slot = done.value
    else:
        raise AssertionError("unexpected suspension")
    need(checked.contract_safe is (slot == 1), "veto")
    return checked.contract_safe, response.body_started, state


def check():
    clock = fixture_clock()
    current = source(MARKET)
    trial = compile_reader(current)
    baseline = compile_reader(old_source(current))
    accepted = (True, True, "1/1 verified")
    unavailable = (False, False, "unavailable")
    original = probe(baseline, clock, False)
    current_result = probe(trial, clock, False)
    repaired = probe(trial, clock, True)
    need(original == repaired == accepted and current_result == unavailable, "clock mismatch")
    # No workers, artificial elapsed times, no sleep. A bad test clock fails
    # before reading one byte, including at a nominal zero transfer duration.
    for ns in (0, 1, 1_000_000, 31_000_000_000):
        need(probe(trial, clock, False, elapsed=ns) == unavailable, "not deterministic")
    allowed = [(0, 0, 0), (29, 0, 1_000_000_000), (0, 29, 1_000_000_000),
               (29, 29, 1_000_000_000), (30, 30, 0), (0, -5, 0)]
    denied = [(31, 0, 0), (0, 31, 0), (0, -6, 0), (0, 0, -1),
              (30, 0, 1), (0, 30, 1), (29, 29, 1_000_000_001)]
    for args in allowed:
        need(probe(trial, clock, True, *args) == accepted, "valid timing denied")
    for args in denied:
        safe, body, state = probe(trial, clock, True, *args)
        need(not safe and state == "stale or invalid response", "stale response admitted")
    need(probe(baseline, clock, False, 30, 0, 1) == accepted, "old code should miss body delay")
    return {"old_clock_original_pass": 1, "old_clock_trial_prebody_failures": 4,
            "extended_clock_trial_pass": 1, "boundary_passes": len(allowed),
            "stale_or_invalid_blocked": len(denied), "clock_ttl_seconds": 30,
            "workers_launched": 0, "external_requests": 0, "full_ballot_verified": False}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
