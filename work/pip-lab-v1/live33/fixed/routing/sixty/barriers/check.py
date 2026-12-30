"""Offline dual-clock checks for the proposed 60-cent dispatcher."""

from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, localcontext
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace as NS


HERE = Path(__file__).resolve().parent
OP = HERE.parents[2] / "operator"
DISPATCH = HERE.parent / "dispatcher.py"
FIRST = HERE.parent / "first/dispatcher.py"
FIRST_PIN = "7215b818b9f618665bee3a45e3351a353bb496d1847bfc3acec22a55350d3d59"
SECOND = HERE.parent / "second/dispatcher.py"
SECOND_PIN = "96936e421f3e7985720bd26a7c15224ce7d2eef879ff8c5a4834d58fbb55913d"
PINS = {"trial03": "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6",
        "trial04": "7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e"}
S = 1_000_000_000
MS = 1_000_000
GAP, PAIR, BATCH = 2_125 * MS, 12*S, 20*S
TICK = 15_625_000
USD, MINT, POOL, PROGRAM = "synthetic-usdc", "synthetic-token", "pool", "legacy"
ENTRY, MINIMUM = 600000, 595560


def need(value, reason):
    if not value:
        raise AssertionError(reason)


class Lock:
    def __init__(self, delay=None):
        self.delay = delay

    async def __aenter__(self):
        if self.delay:
            self.delay()
        return self

    async def __aexit__(self, *args):
        return False


class Clock:
    """Exact integer timestamps. Each scripted wake can advance axes independently."""
    def __init__(self, *, queue=(0, 0), wakes=(), tick=TICK, origin=100*S):
        self.w, self.m = 1000*S, origin
        self.queue = queue
        self.wakes, self.tick = list(wakes), tick
        self.sleeps = []

    def time(self):
        return self.w / S

    def time_ns(self):
        return self.w

    def monotonic(self):
        return self.m / S

    def monotonic_ns(self):
        return self.m

    def get_clock_info(self, name):
        need(name == "monotonic", "Unexpected clock")
        return NS(resolution=self.tick/S)

    def advance(self, delta):
        wall, mono = delta if isinstance(delta, tuple) else (delta, delta)
        self.w += wall
        self.m += mono

    async def sleep(self, delay):
        ns = round(delay*S)
        need(ns >= 0 and len(self.sleeps) < 8, "Unbounded residual wait")
        self.sleeps.append(ns)
        self.advance(self.wakes.pop(0) if self.wakes else ns)

    def timeout(self, timeout):
        # Permit exact-boundary delivery even if cancellation would normally
        # arrive later. The dispatcher's own deadlines must still hold.
        need(0 < timeout <= 20, "Timeout exceeds pricing budget")
        return Lock()

    def Lock(self):
        return Lock(lambda: self.advance(self.queue))


class Client:
    auth, params, headers = None, {}, {}
    follow_redirects, cookies = False, {}

    def build_request(self, verb, url):
        need(verb == "GET", "Only local read preflight allowed")
        return NS(method=verb, url=url, headers={"host": "api.jup.ag"})


def read(path, digest):
    data = path.read_bytes()
    need(sha256(data).hexdigest() == digest, path.name)
    return data


def select(script, names):
    chosen = []
    required = set(names.split()) if names else None
    for n in ast.parse(script).body:
        key = ast.unparse(n.targets[0]) if isinstance(n, ast.Assign) else getattr(n, "name", None)
        if required is None and (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                                 or key in ("_NS", "_GAP_NS", "_Window")):
            chosen.append(n)
        elif required and key in required:
            chosen.append(n)
            required.remove(key)
    need(not required, f"Missing definitions {required}")
    part = ast.Module(chosen, [])
    need(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(part)), "Import")
    return part


@lru_cache(maxsize=1)
def sources():
    files = {
        "core/models": "Candidate Plan GAS_USD SWAP_FEE_PCT MAX_SLIPPAGE_PCT",
        "core/limits": "FIXED BALANCE BUDGET FLOOR MIN_ENTRY MAX_ENTRY Limits "
                       "_FIXED _CAPITAL balance_limits limits_for",
        "agents/trade": "plan_and_limits",
        "agents/common": "fresh number",
        "agents/proof": "migration_problem MIGRATION_TTL impact_text",
        "data/market_checks": "Unavailable QUOTE",
        "data/entry_quotes": "_Pace _GAP _BATCH_SECONDS _RAYDIUM _DEXES _EXCLUDE _SLIP "
                             "_raw _impact _route _BridgeMismatch _reject_split_detour "
                             "clear_quote _reference_check",
        "data/route_preview": "SLIP BUILD params eligible priced ImpactLimit",
        "data/reference_rate": "Stamp Proof PREVIEW_DEX_TTL _number _integer _observation "
                               "_stamp _fresh capture reference_usdc",
        "data/select_preview": "disconnected _reference preview_rate reference_options _number",
        "data/reference_deadline": "_Bound _wall _tick _spent _identity capture_deadline deadline_at",
        "live/admission": "Blocked require Intent validate_route_price",
    }
    records = {}
    for stage, pin in PINS.items():
        manifest = json.loads(read(OP / (stage+".json"), pin))
        for name, symbols in files.items():
            path = name + ".py"
            tree = select(read(OP / stage / path, manifest[path]), symbols)
            if name in records:
                need(ast.dump(records[name]) == ast.dump(tree), f"Changed helper {name}")
            records[name] = tree
    return {key: compile(tree, "<inert "+key+">", "exec") for key, tree in records.items()}


def environment(clock, code):
    g = dict(dataclass=dataclass, field=field, replace=replace, Decimal=Decimal, D=Decimal,
             localcontext=localcontext, Fraction=Fraction, math=math, re=re, Mapping=Mapping,
             ROUND_CEILING=ROUND_CEILING, ROUND_DOWN=ROUND_DOWN,
             asyncio=clock, time=clock, _PACING={}, _COOL={}, USDC=USD, WSOL="wrapped",
             TOKEN_PROGRAM=PROGRAM, TOKEN_2022="extended", DEXES="synthetic",
             mint_address=lambda x: x in (MINT, POOL),
             canonical_pump_address=lambda c: c.mint == MINT and c.pair == POOL)
    scripts = sources()
    for name in ("core/models", "core/limits", "agents/common", "agents/proof", "agents/trade",
                 "data/market_checks", "data/entry_quotes", "live/admission"):
        exec(scripts[name], g)
    g["_impact_text"] = g["impact_text"]
    for name, label in (("data/route_preview", "route_preview"), ("data/reference_rate", "rate"),
                        ("data/reference_deadline", "limits"),
                        ("data/select_preview", "selector")):
        local = dict(g)
        exec(scripts[name], local)
        g[label] = NS(**local)
    g["route_preview"].placeholder = lambda: "local-preflight-point"
    exec(code, g)
    return g


def payload(sell):
    amount = MINIMUM if sell else ENTRY
    src, dst = (MINT, USD) if sell else (USD, MINT)
    amounts = dict(inputMint=src, outputMint=dst, inAmount=str(amount), outAmount=str(amount))
    info = dict(**amounts, ammKey=POOL, label="Pump.fun Amm")
    return dict(**amounts, otherAmountThreshold=str((amount*9926 + 9999)//10000),
                router="metis", swapMode="ExactIn", slippageBps=74,
                priceImpactPct="0.001", routePlan=[dict(swapInfo=info, bps=10000)])


def proposal(path=DISPATCH):
    # Only local dispatch functions. Imports, transports and any entry point
    # are deliberately unreachable from this synthetic experiment.
    return compile(select(path.read_bytes(), None), "<dispatcher>", "exec")


def probe(code, *, queue=(0, 0), wakes=(), tick=TICK, origin=100*S,
          latency=(0, 0), age=None, before=None, after=None, permissive=False,
          prior=None, outer_fence=False):
    clock = Clock(queue=queue, wakes=wakes, tick=tick, origin=origin)
    g, client = environment(clock, code), Client()
    before, after, age = before or {}, after or {}, age or {}
    now = clock.time()
    c = g["Candidate"](mint=MINT, symbol="LAB", price=1., observed_at=now-age.get("market", 1),
        source="live", pair=POOL, dex_id="pumpswap", quote_mint=USD, token_program=PROGRAM,
        mint_check="verified", mint_decimals=6, contract_safe=True, migration_verified=True,
        migration_at=now-age.get("migration", 1), migration_source="Solana finalized · PumpSwap",
        migration_mint=MINT, migration_pool=POOL, liquidity_usd=51000.,
        btc_change_pct=0., sol_change_pct=0., volatility_pct=1.)
    book = dict(mode="live", execution="real", reference_only=True, connected=False, armed=False,
                authorized=False, pending=False, funded=False, protective_stops_active=False,
                positions=[], stale=[], halt_until=0)
    # Only the separate frozen arithmetic helper sees the balance profile.
    model = dict(book, funded=True, budget=10., capital=8., capital_exact="8.00", equity=8.,
                 cash=7.40, risk_mode="balance_no_pause", halt_policy="no_pause")
    planned, _ = g["plan_and_limits"](c, model)
    need(planned.amount == .6 and planned.gas_usd == .02 and not book["funded"], "Native plan")
    rate = g["rate"]
    stamps = [rate.Stamp(now, clock.m, age.get(k, 0), 0.) for k in ("mint", "price")]
    proof = rate.capture(c, cycle=1, slot=5000, block=5000, raw_usdc=Decimal(1),
                         mint_clock=stamps[0], price_clock=stamps[1])
    preview = g["route_preview"]
    opts = g["selector"].reference_options(book, c, planned.amount, mode="live", watching=True,
        disarmed=lambda: True, cycle=1, proof=proof, clock=lambda: (clock.time(), clock.m),
        reference_usdc=rate.reference_usdc, eligible=preview.eligible, priced=preview.priced)
    need(opts is not None, "Control rejected before the intended fault")
    limits = g["limits"]
    bound = limits.capture_deadline(c, proof, now=now, tick_ns=clock.m)
    need(bound is not None, "Synthetic deadline unavailable")
    starts, handoffs, events, wrong = [], [], [], []
    if prior is not None:
        pace = g["_Pace"]()
        pace._control_wall_due_ns = clock.w - prior[0] + GAP
        pace._control_due_ns = clock.m - prior[1] + GAP
        pace.due = pace._control_due_ns/S
        g["_PACING"][client] = pace

    def action(effect):
        if effect == "cooldown":
            g["_COOL"][client] = {"api.jup.ag": clock.monotonic() + 60}
        elif effect is not None:
            clock.advance(effect)

    def guard(candidate, usdc):
        seq = len(events) + 1
        action(before.get(seq))
        ok = opts["reference_guard"](candidate, usdc)
        events.append((len(starts), clock.w, clock.m, ok))
        action(after.get(seq))
        return True if permissive else ok

    async def request(bound, method, url, *, ttl, auth, params):
        handoffs.append((clock.w, clock.m))
        if outer_fence and rate.reference_usdc(c, proof, cycle=1, now=clock.time(),
                                             tick_ns=clock.m) != 1.:
            raise g["Unavailable"]("expired at coordinator")
        index = len(starts)
        starts.append((clock.w, clock.m))
        candidate = payload(index > 0)
        if (bound is not client or method != "GET" or url != g["QUOTE"] or auth is not None
                or ttl != 8 or params["amount"] != candidate["inAmount"]
                or params["slippageBps"] != "74" or "taker" in params
                or params["inputMint"] != candidate["inputMint"]
                or params["outputMint"] != candidate["outputMint"] or index >= 2):
            wrong.append(index)
        clock.advance(latency[index])
        return candidate

    job = g["dispatch"](client, c, planned, method="Order", usdc=opts["usdc"],
                        reference_guard=guard, request=request)
    try:
        job.send(None)
    except StopIteration as finished:
        result = finished.value
    else:
        raise AssertionError("Attempted a real delay")
    need(not wrong, f"Unexpected request {wrong}")
    if result.quote_full:
        need((result.entry_quote_raw, result.tokens_quote_raw, result.return_quote_raw,
              result.quote_usdc_price) == (ENTRY, MINIMUM, int(payload(True)["otherAmountThreshold"]), 1.),
             "Wrong measured quantities")
    else:
        need(result == g["clear_quote"](result, result.quote_status), "Partial evidence escaped")
    limit = limits.deadline_at(bound, result, now=clock.time(), tick_ns=clock.m)
    return NS(starts=[(w-1000*S, m-origin) for w,m in starts], sleeps=clock.sleeps,
              handoffs=len(handoffs), current=limit is not None and limit >= clock.time(),
              guard=[(n, w-1000*S, m-origin, ok) for n,w,m,ok in events],
              full=result.quote_full, status=result.quote_status,
              elapsed=(clock.w-1000*S, clock.m-origin))


def tests(code):
    groups = {}

    def case(group, label, count, accepted=False, *, sleeps=None, **inputs):
        r = probe(code, **inputs)
        need(len(r.starts) == count and r.full is accepted, f"{label}: {r}")
        need(len(r.sleeps) <= 3, f"{label}: unbounded correction")
        if sleeps is not None:
            need(r.sleeps == sleeps, f"{label}: sleeps {r.sleeps} != {sleeps}")
        if len(r.starts) == 2:
            for axis in (0, 1):
                elapsed = r.starts[1][axis] - r.starts[0][axis]
                need(GAP <= elapsed <= PAIR, f"{label}: interval {elapsed}")
        if accepted:
            need(max(r.elapsed) < BATCH, f"{label}: batch overrun")
            need(r.current, f"{label}: deadline expired")
            need(all(r.elapsed[i]-r.starts[0][i] <= PAIR for i in (0, 1)),
                 f"{label}: completed outside pair clock")
        groups[group] = groups.get(group, 0) + 1
        return r

    baseline = case("spacing", "exact starts", 2, True, sleeps=[GAP])
    need(baseline.starts == [(0, 0), (GAP, GAP)], "Baseline handoffs")
    need([e[0] for e in baseline.guard] == [0, 0, 1, 1, 2, 2], "Guard hook sequence")
    case("spacing", "reply beyond due", 2, True, latency=(GAP + MS, 0), sleeps=[])
    case("spacing", "short body", 2, True, latency=(S, 0), sleeps=[GAP-S])
    case("spacing", "one early timer", 2, True, wakes=[GAP-8*MS], sleeps=[GAP, 8*MS])
    for previous in ((GAP, S), (S, GAP), (S, S)):
        held = case("spacing", "earlier start carried", 2, True, prior=previous,
                    sleeps=[GAP-S, GAP])
        need(held.starts[0] == (GAP-S, GAP-S), "Skipped inherited spacing")
    for wake in ((GAP-1, GAP), (GAP, GAP-1), GAP-1):
        case("spacing", "one nanosecond short", 2, True, origin=10**17, wakes=[wake],
             sleeps=[GAP, 1])
    for tick in (MS, TICK, 32*MS):
        case("residual", "bounded timer correction", 2, True, tick=tick,
             wakes=[GAP-8*MS, 4*MS], sleeps=[GAP, 8*MS, 4*MS+min(tick, 16*MS)])
    case("residual", "half remaining batch room", 2, True, queue=BATCH-GAP-6*MS,
         wakes=[GAP-8*MS, 4*MS], sleeps=[GAP, 8*MS, 7*MS])
    case("residual", "half remaining pair room", 2, True, latency=((PAIR-GAP-6*MS, 0), 0),
         wakes=[GAP-8*MS, 4*MS], sleeps=[GAP, 8*MS, 7*MS])
    case("residual", "second wake did not advance", 1, wakes=[GAP-8*MS, 0], sleeps=[GAP, 8*MS])
    case("residual", "stalled monotonic wake", 1, wakes=[GAP-8*MS, (4*MS, 0)],
         sleeps=[GAP, 8*MS])
    case("residual", "padded timer still early", 1, wakes=[GAP-8*MS, 4*MS, 4*MS-1],
         sleeps=[GAP, 8*MS, 4*MS+TICK])
    case("residual", "second wait impossible", 1, queue=BATCH-GAP-10*MS,
         wakes=[(GAP-8*MS, GAP+3*MS)], sleeps=[GAP])
    case("residual", "third wait impossible", 1, queue=BATCH-GAP-10*MS,
         wakes=[GAP-8*MS, (4*MS, 14*MS+1)], sleeps=[GAP, 8*MS])
    for invalid in (0, -1, float("nan"), float("inf")):
        case("residual", "invalid measured resolution", 1, tick=invalid,
             wakes=[GAP-8*MS, 4*MS], sleeps=[GAP, 8*MS])
    for axis in (0, 1, 2):
        def step(n):
            return (n, 0) if axis == 0 else (0, n) if axis == 1 else n

        case("batch", "queue at twenty", 0, queue=step(BATCH))
        case("batch", "one nanosecond of room", 2, True, queue=step(BATCH-GAP-1))
        case("batch", "exit at twenty", 1, queue=step(BATCH-GAP))
        case("batch", "final sample at twenty", 2, queue=step(BATCH-GAP-S),
             latency=(0, step(S)))
        case("pair", "complete at twelve", 2, True, latency=(0, step(PAIR-GAP)))
        case("pair", "one nanosecond over", 2, latency=(0, step(PAIR-GAP+1)))
        case("pair", "entry reply too late", 1, latency=(step(PAIR+1), 0))
        case("pair", "guard overrun before reverse", 1, after={4: step(PAIR-GAP+1)})
        case("pair", "overrun before publication", 2, after={6: step(PAIR-GAP+1)})
        for read in (0, 1):
            interval = [0, 0]
            interval[read] = step(-1)
            r = case("rollback", "clock regression in response", read+1,
                     latency=interval, permissive=True)
            need("invalid quote clock" in r.status, "Rollback misclassified")
        case("rollback", "clock regression in guard", 1, after={4: step(-1)}, permissive=True)
    case("pair", "wall catches up at equality", 2, True, latency=((PAIR-GAP, 0), 0))
    case("pair", "monotonic catches up at equality", 2, True, latency=((0, PAIR-GAP), 0))
    case("pair", "entry at twelve", 2, True, latency=(PAIR, 0), sleeps=[])
    for hook, count in ((1, 0), (2, 0), (3, 1), (4, 1)):
        r = case("cooldown", "cooldown inside proof", count, after={hook: "cooldown"})
        need("on cooldown" in r.status, "Cooldown lost")
    for field, threshold in (("mint", 30), ("price", 60), ("market", 90), ("migration", 90)):
        age = {field: threshold - 3}
        case("expiry", field+" exact TTL", 2, True, age=age, latency=(0, 3*S-GAP))
        case("expiry", field+" stale first read", 1, age=age, latency=(3*S+1, 0))
        case("expiry", field+" stale second read", 2, age=age, latency=(0, 3*S-GAP+1))
        case("expiry", field+" stale entry proof", 0, age=age, before={2: 3*S+1})
        case("expiry", field+" stale reverse proof", 1, age=age, before={4: 3*S-GAP+1})
        case("expiry", field+" stale final proof", 2, age=age, before={6: 3*S-GAP+1})
        case("expiry", field+" stale time stalled", 1, age=age, latency=((0, 3*S+1), 0))
        case("expiry", field+" stale wall only", 1, age=age, latency=((3*S+1, 0), 0))
    return groups


def no_fit(code):
    # Preserve the original charge to the queue before testing its repair.
    original = compile(select(read(FIRST, FIRST_PIN), None), "<first proposal>", "exec")
    cases = [dict(queue=value) for value in (BATCH-GAP, (BATCH-GAP, 0), (0, BATCH-GAP))]
    cases += [dict(latency=(value, 0)) for value in ((PAIR-GAP+1, 0), (0, PAIR-GAP+1))]
    for args in cases:
        first, amended = (probe(version, **args) for version in (original, code))
        need(first.starts == amended.starts and len(first.starts) == 1, "No-fit start")
        need(not first.full and not amended.full and first.sleeps == [GAP] and not amended.sleeps,
             "An impossible wait consumed time")
    return len(cases)


def precision(code):
    # A floating residual can sit a few femtoseconds above the *inclusive*
    # pair limit. Only the scheduling estimate may round to a nanosecond.
    old = compile(select(read(SECOND, SECOND_PIN), None), "<second proposal>", "exec")
    inputs = dict(latency=((PAIR-GAP, 0), 0), wakes=[GAP-8*MS, 4*MS])
    original = probe(old, **inputs)
    fixed = probe(code, **inputs)
    need(not original.full and original.status == "exit expired round trip"
         and original.sleeps == [GAP, 8*MS] and len(original.starts) == 1, "Lost original edge")
    need(fixed.full and fixed.current and fixed.starts[-1] == (PAIR, GAP)
         and fixed.sleeps == [GAP, 8*MS, 4*MS], "Exact residual rejected")
    over = probe(code, **(inputs | dict(latency=((PAIR-GAP+1, 0), 0))))
    need(not over.full and len(over.starts) == 1 and not over.sleeps, "Scheduling crossed pair limit")
    origin = 10**17
    final_ns = probe(code, queue=BATCH-GAP-1, origin=origin)
    more_room = probe(code, queue=BATCH-GAP-30, origin=origin)
    need(not final_ns.full and final_ns.elapsed[1] == BATCH-1 and len(final_ns.starts) == 1
         and final_ns.status == "exit quote timed out" and more_room.full,
         "Conservative float deadline changed")
    # The independent frozen helper still compares a floating monotonic clock.
    clock = Clock(origin=origin)
    g = environment(clock, code)
    deadline = clock.monotonic() + 20
    clock.advance(BATCH-1)
    need(clock.monotonic() == deadline and clock.m < origin+BATCH, "Expected rounded edge")
    try:
        g["_reference_check"](lambda *_: True, None, 1., deadline)
    except TimeoutError:
        return dict(exact_pair_residual_ns=4*MS, conservative_batch_hold_ns=1)
    raise AssertionError("Expected the pinned floating deadline to hold")


def challenge(code):
    # An injected guard gives a correct answer and then stalls before returning.
    # Model the coordinator's separate at-send and at-review checks, without
    # claiming a test of real enrollment, transport or publication.
    covered = 0
    for field, initial in (("mint", 27), ("price", 57)):
        for hook in (2, 4, 6):
            params = dict(age={field: initial}, after={hook: 3*S+1 if hook == 2 else 3*S-GAP+1})
            local = probe(code, **params)
            protected = probe(code, outer_fence=True, **params)
            if hook == 6:
                need(local.full and protected.full and not local.current and not protected.current,
                     f"Expired local publication should lose credit {field}")
            else:
                expected = 1 if hook == 2 else 2
                need(local.handoffs == protected.handoffs == expected and
                     len(local.starts) == expected and len(protected.starts) == expected-1
                     and not protected.full and "expired at coordinator" in protected.status,
                     f"Stale handoff {field} {hook}")
            covered += 1
    return covered


def check():
    code = proposal()
    groups = tests(code)
    return dict(verified_helpers=len(sources()), cases=groups, corrected_waits=no_fit(code),
                coordinator_boundaries=challenge(code), precision=precision(code), external_requests=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
