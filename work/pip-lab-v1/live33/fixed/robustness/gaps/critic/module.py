"""Isolated future-header challenge. No application imports or transport."""
import ast
from dataclasses import replace
from email.utils import formatdate, parsedate_to_datetime
from hashlib import sha256
import math
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS


FIXED = Path(__file__).resolve().parents[3]
DATA = FIXED / "operator/trial01/data"
N, WALL, TICK = 10**9, 1_800_000_000, 10**11


def pinned(path, digest):
    assert sha256(path.read_bytes()).hexdigest() == digest, path
    return path


def date_boundary(source):
    # Isolate the transport's Date comparison, using a real IMF-fixdate string
    # and a simulated receipt instant. No response or HTTP client is created.
    node, = [item for item in ast.walk(ast.parse(source)) if isinstance(item, ast.Compare)
             and any(isinstance(x, ast.NamedExpr) and x.target.id == "date_age" for x in item.comparators)]
    code = compile(ast.Expression(node), "<receipt date predicate>", "eval")
    for receipt, allowed, age in (
        (WALL - 5, True, -5),
        (math.nextafter(WALL-5, -math.inf), False, -5 - math.ulp(float(WALL))),
        (math.nextafter(float(WALL), -math.inf), True, -math.ulp(float(WALL))),
        (WALL - 1e-9, True, 0),
        (WALL, True, 0)):
        env = dict(time=NS(time=lambda: receipt), parsedate_to_datetime=parsedate_to_datetime,
                   r=NS(headers={"date":formatdate(WALL, usegmt=True)}), ttl=30)
        assert eval(code, env) is allowed and env["date_age"] == age


def routing():
    # Only the frozen pure guard and dispatcher refusal path are exercised.
    env = dict(time=NS(monotonic=lambda: 1, monotonic_ns=lambda: N), Unavailable=ValueError,
               Candidate=object, Plan=object, route_preview=NS(ImpactLimit=ArithmeticError),
               clear_quote=lambda c, reason: NS(),
               replace=lambda c, **kwargs: NS(**kwargs))
    for path, digest, function in (
        (DATA / "entry_quotes.py", "bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1", "_reference_check"),
        (FIXED / "routing/control/dispatcher.py", "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9", "dispatch")):
        tree = ast.parse(pinned(path, digest).read_bytes())
        node, = [n for n in tree.body if getattr(n, "name", "") == function]
        exec(compile(ast.Module([node], []), str(path), "exec"), env)
    for method in ("Order", "Build"):
        def forbidden(*args, **kwargs):
            raise AssertionError("unexpected dispatch")
        coro = env["dispatch"](None, None, None, method=method, usdc=1.0,
                               reference_guard=None, request=forbidden)
        try:
            coro.send(None)
        except StopIteration as done:
            assert done.value.quote_status == "entry invalid comparison preflight"
        else:
            raise AssertionError("missing guard reached an await")
        finally:
            coro.close()
    return env["_reference_check"]


def run():
    rate = run_path(str(pinned(DATA / "reference_rate.py", "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4")))
    select = run_path(str(pinned(DATA / "select_preview.py", "355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12")))
    publish = run_path(str(pinned(FIXED / "operator/trial02/data/reference_deadline.py",
                                  "b22cc92cf632ece2311764a8704a9796a09314b7d6961c9fc5b97b4d250c9af1")))
    transport = pinned(DATA / "market_checks.py", "3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76").read_text(encoding="utf-8-sig")
    assert "-5 <= (date_age :=" in transport and "headers_ns, age, date_age)" in transport
    date_boundary(transport)
    guard = routing()
    c = NS(source="live", mint="m", pair="p", quote_mint="q", dex_id="pumpswap",
           token_program="demo", mint_check="verified", mint_decimals=6, price=.01,
           observed_at=WALL-5, migration_at=WALL-3, migration_verified=True,
           migration_source="Solana finalized · PumpSwap", contract_safe=True,
           quote_full=True, entry_quote_raw=500000, quote_usdc_price=1.0)
    book = dict(mode="live", execution="real", protective_stops_active=False, connected=False,
                armed=False, authorized=False, pending=False, funded=False, positions=[],
                stale=[], halt_until=0, reference_only=True)
    stamp = rate["Stamp"]
    base = dict(cycle=1, slot=800, block=800, raw_usdc=1,
                price_clock=stamp(WALL,TICK,0,0), mint_clock=stamp(WALL,TICK,0,0))
    control = rate["capture"](c, **base)
    assert control is not None
    failed = accepted = 0
    advances = ((0, 0), (6, 6), (6, 0), (0, 6))
    dates = (-5, -4, -3, -2, -1, -.5, -math.ulp(float(WALL)), -1e-9, -0.0, 0, .5)
    for key, ttl in (("mint_clock",30), ("price_clock",60)):
        for age in (0, 9):
            for delta in dates:
                # The source's transfer-time envelope with an instantaneous body.
                assert -5 <= delta <= ttl and max(age, delta) <= ttl
                fields = {key:stamp(WALL, TICK, age, delta)}
                proof = rate["capture"](c, **(base | fields))
                ok = delta >= 0
                assert (proof is not None) == ok
                # Force a structurally complete invalid Proof past capture as an
                # independent downstream challenge. Never normalize the date.
                attempted = replace(control, **fields)
                for w, m in advances:
                    now, tick = WALL+w, TICK+m*N
                    c.quote_at = c.exit_quote_at = now
                    review = []
                    actual = rate["reference_usdc"](c, attempted, cycle=1, now=now, tick_ns=tick)
                    opts = select["reference_options"](book, c, .50, mode="live", watching=True,
                        disarmed=lambda: True, cycle=1, proof=attempted, clock=lambda: (now,tick),
                        reference_usdc=rate["reference_usdc"], eligible=lambda *_: True,
                        priced=lambda *_: True, on_selected=review.append)
                    bound = publish["capture_deadline"](c, attempted, now=now, tick_ns=tick)
                    end = publish["deadline_at"](bound, c, now=now, tick_ns=tick)
                    if ok:
                        assert actual == 1.0 and end >= now and review[0](c,now,tick)
                        guard(opts["reference_guard"], c, 1.0, 2)
                        accepted += 1
                    else:
                        assert actual is opts is bound is end is None and not review
                        failed += 1
        assert rate["capture"](c, **(base | {key:stamp(WALL,TICK,ttl+1,0)})) is None
    assert (failed,accepted) == (128,48)
    return dict(negative_rejected=failed, controls=accepted, no_guard_refusals=2,
                excessive_age_rejected=2, wall_ulp_ns=math.ulp(float(WALL))*N)
