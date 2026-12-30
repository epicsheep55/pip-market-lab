"""Child-only clock probe of the operator's enrollment, review and publication logic."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]/"operator/study/prototype.py"


def isolated(event, args):
    if event in ("socket.connect", "socket.sendto", "socket.getaddrinfo", "socket.bind",
                 "os.system", "subprocess.Popen"):
        raise AssertionError("request outside inert observation fixture")


class Clock:
    usec = 1_000_000_000
    nsec = 1_000_000_000_000

    def set(self, offset, *, monotonic_only=False):
        assert self.nsec <= 1_000_000_000_000 + offset * 1_000
        self.nsec = 1_000_000_000_000 + offset * 1_000
        if not monotonic_only:
            self.usec = 1_000_000_000 + offset

    def time(self):
        return self.usec / 1_000_000

    def time_ns(self):
        return self.usec * 1_000

    def monotonic(self):
        return self.nsec / 1_000_000_000

    def monotonic_ns(self):
        return self.nsec


class Inert:
    auth = None
    params = cookies = headers = {}
    follow_redirects = False

    def build_request(self, *args):
        return SimpleNamespace(headers={})


class Projection:
    """The two flags entering the collector. No transport, decoded route or dispatch."""
    def __init__(self, after):
        self.after = after

    def finish(self, us, ns, checked, fresh):
        self.after()
        return dict(event="pair",checks_ok=checked, fresh_now=fresh)

    def measures(self):
        return None


async def probe(original, *, near=None, delay=0, late_vote=2, monotonic_only=False,
                frozen=True, mismatch=None, alternating=False, wait_us=0, margin_us=10_000):
    e = original.copy()
    now = Clock()
    if frozen:
        text = (HERE/"first/guards.txt").read_bytes()
        record = json.loads((HERE/"first/fingerprint.json").read_bytes())
        assert record["selection_sha256"] == sha256(text).hexdigest()
        exec(compile(text, "initial-guards", "exec"), e)
    else:
        e = original
    from core.models import Candidate
    from data.reference_rate import capture, Stamp
    from live.tokens import TOKEN_PROGRAM
    from solders.pubkey import Pubkey
    safety = e["safety"]
    real_evaluate = e["VotingEngine"]()
    seen, evaluations = [], []
    reference = e["REFERENCE"]
    waits = []
    edge = margin_us / 1_000_000

    def candidate(index):
        asset = Pubkey.from_bytes(bytes([9 + index])*32)
        _, pool, _ = e["migration"]._pump_pool(asset, Pubkey.from_string(e["USDC"]))
        return Candidate(
            mint=str(asset), pair=str(pool), symbol="fixture", creator="synthetic", price=1.,
            observed_at=999.5, quote_mint=e["USDC"], dex_id="pumpswap", age_minutes=100.,
            mint_disabled=True, freeze_disabled=True, contract_safe=True,
            audit_at=407.5+edge if near==("audit",index) else 1000.,
            migration_verified=True, migration_mint=str(asset), migration_pool=str(pool),
            migration_source="Solana finalized · PumpSwap", migration_at=1000.,
            mint_decimals=6, token_program=TOKEN_PROGRAM, mint_check="verified",
            lp_locked_pct=99., liquidity_usd=50000., largest_pct=3., top10_pct=25.)

    async def discover(client, p, seen_state):
        now.set(250_000)
        return [candidate(1),candidate(2)], dict(slots="1,2", ranked=2, state="selected")

    async def screen(client, rows, *, cycle_started, position, warnings):
        now.set(500_000)
        out = []
        for i, c in enumerate(rows):
            stamp = Stamp(now.time(), now.nsec, 0, 0.)
            mint = replace(stamp,date_age=22.5 if alternating else 23-edge) if near==("mint",i+1) else stamp
            proof = capture(c,cycle=position,slot=100,block=101,raw_usdc=1,price_clock=stamp,
                            mint_clock=mint)
            assert proof is not None
            item = safety._result(i,position,cycle_started,c,proof,"ready")
            if i == 1 and mismatch == "position":
                item = replace(item,position=position+1)
            if i == 1 and mismatch == "base":
                item = replace(item,cycle_started=cycle_started+.25)
            if i == 1 and mismatch == "index":
                item = replace(item,index=0)
            out.append(item)
        return tuple(out)

    async def observations(client, rows, *, cycle_started):
        now.set(1_000_000)
        return tuple(replace(c,seller_wallets=1, flow_at=1000., btc_change_pct=0.,
                             sol_change_pct=0.,volatility_pct=1.,
                             macro_at=407.5+edge if near==("macro",i) else 1000.,
                             sale_at=887.5+edge if near==("sale",i) else 1000.)
                     for i,c in enumerate(rows,1))

    async def completed(item):
        # Supply the successful dispatcher's result at synthetic completion.
        # Never call an endpoint or the lifecycle entry points.
        item.applied = True
        item.f.active = item
        offset = 1_000_000 + (item.slot - 1)*4_250_000
        now.set(offset)
        assert item.safe()
        at = now.time()
        now.set(offset+2_125_000)
        assert item.safe()
        item.quote = replace(
            item.c, quote_full=True, quote_status="verified", quote_at=at, exit_quote_at=now.time(),
            entry_quote_raw=item.raw, tokens_quote_raw=item.raw, return_quote_raw=item.raw-20_000,
            impact_pct=.2, quote_pool=item.c.pair, quote_mint_in_scope=item.c.mint,
            quote_usdc_price=1.)
        item.issued = 2
        item.next = item.quote.return_quote_raw
        def after():
            if item.slot == 2 and alternating:
                now.nsec += 150_000_000
        item.pair = Projection(after)
        item.bounded = e["bind_pair"](item.controls[0],item.quote)
        now.set(offset+2_250_000)
        item.end = e["clocks"]()
        assert item.valid(item.end)
        if item.slot == 2 and alternating:
            now.usec += 400_000
        seen.append(item)
        item.f.active = None

    async def vote(c,book,time_at):
        evaluations.append(now.usec)
        decision, plan = await real_evaluate.evaluate(c,book,time_at)
        assert book is reference and not decision.approved
        if len(evaluations)==late_vote and delay:
            now.set(7_500_000+wait_us+delay,monotonic_only=monotonic_only)
        return decision, plan

    def unavailable(*args,**kwargs):
        raise AssertionError("reader invoked")

    async def review_wait(seconds):
        assert wait_us and seconds == wait_us/1_000_000
        await asyncio.sleep(seconds)
        now.usec += wait_us
        now.nsec += wait_us*1000
        waits.append(wait_us)

    loop = SimpleNamespace(sleep=review_wait,Lock=asyncio.Lock) if wait_us else asyncio
    with (patch.dict(original, {"time":now}),
          patch.dict(e, {"time":now,"asyncio":loop}),
          patch.object(safety,"time",now),
          patch.object(e["route"],"time",now),
          patch.object(e["discover"],"discover",discover),
          patch.object(safety,"screen",screen),
          patch.object(e["observe"],"observe",observations),
          patch.object(e["preview"],"placeholder",lambda:"synthetic-only"),
          patch.object(e["route"],"dispatch",unavailable),
          patch.object(e["Attempt"],"run",completed)):
        fence = e["Fence"](None, now.usec, now.usec+1_800_000_000, HERE, offline=True)
        study = e["Study"](fence,Inert())
        study.engine = SimpleNamespace(evaluate=vote)
        try:
            row = await study.collect(1)
        except ValueError as err:
            if mismatch and str(err)=="bound check failed" and fence.phase=="safety":
                assert not seen and not study.enrolled and not waits
                return dict(rejected_before_assignment=True)
            raise
        assert [entry["slot"] for entry in row["rows"]] == [1,2]
        assert [entry["amount"] for entry in row["rows"]] == [750000,750000]
        assert waits == ([wait_us] if wait_us else [])
        final = e["clocks"]()
        def check(item):
            at, tick, prior = *item.review_time,item.limit
            limit = e["deadline_at"](item.bound,item.quote,now=now.time(),tick_ns=now.nsec,
                                      previous=(at,tick,prior))
            return bool(item.allow_at_review and now.nsec-fence.base[1]<30_000_000_000
                        and limit and now.time()<=limit and item.valid(final))
        return dict(accepted=[bool(s["preflight"]) for s in row["rows"]],
                    review=[s["attempt"]["checks_ok"] if s["attempt"] else False for s in row["rows"]],
                    marked=[s["attempt"]["fresh_now"] if s["attempt"] else False for s in row["rows"]],
                    final=[check(item) for item in seen],
                    vote_us=[t-row["review_us"] for t in evaluations],
                    final_us=now.usec-row["review_us"], count=len(seen))


async def run(module):
    original = module["clocks"].__globals__
    case = {"control":await probe(original)}
    assert case["control"]["marked"] == case["control"]["final"] == [True,True]
    for key in ("sale","audit","macro","mint"):
        item = await probe(original,near=(key,1),delay=250_000)
        assert item["marked"] == [True,True] and item["final"] == [False,True], (key,item)
        case[key] = item
    item = await probe(original,near=("sale",1),delay=250_000,monotonic_only=True)
    assert item["marked"] == [True,True] and item["final"] == [False,True]
    case["frozen_utc"] = item
    item = await probe(original,near=("mint",2),delay=250_000)
    assert item["marked"] == item["final"] == [True,False]
    case["last_close"] = item
    item = await probe(original,near=("mint",2),delay=250_000,late_vote=1)
    assert item["vote_us"] == [0,250_000] and item["review"] == [True,False]
    case["later_review"] = item
    item = await probe(original,delay=22_500_000)
    assert item["marked"] == [True,False] and item["final"] == [False,False]
    case["cycle_cutoff"] = item
    for key in ("base","position"):
        case[key] = await probe(original,mismatch=key)
    return case


async def revised(module):
    original = module["clocks"].__globals__
    async def check(**kwargs):
        return await probe(original, frozen=False, **kwargs)
    case = {"control":await check()}
    for key in ("sale","audit","macro","mint"):
        item = await check(near=(key,1),delay=250_000)
        case[key] = item
    case["frozen_utc"] = await check(near=("sale",1),delay=250_000,monotonic_only=True)
    case["last_close"] = await check(near=("mint",2),delay=250_000)
    case["later_review"] = await check(near=("mint",2),delay=250_000,late_vote=1)
    case["cycle_cutoff"] = await check(delay=22_500_000)
    case["alternating"] = await check(near=("mint",1),alternating=True)
    for key in ("base","position"):
        case[key] = await check(mismatch=key)
    return case


def verify():
    if not __debug__:
        raise RuntimeError("Use ordinary assertions")
    with asyncio.Runner() as runner:
        # Windows builds the event loop's internal self-pipe during initialization.
        runner.get_loop()
        sys.addaudithook(isolated)
        baseline = runner.run(run(runpy.run_path(str(SOURCE))))
        revision = runner.run(revised(runpy.run_path(str(SOURCE.with_name("candidate.py")))))
        return dict(original=baseline, revision=revision)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
