"""Pinned source inspection plus a deterministic scheduling example. No app imports."""
from pathlib import Path
from hashlib import sha256
import json

SCREEN = Path(__file__).resolve().parents[3] / "steps/screen"
COMMON = {
    "main.py": "844fcba2ecc344a1270e9160d80838f66257bc143cc15e937452853ee7ebfb0e",
    "core/supervisor.py": "3cd5f9c3bbd6d40a512e0ddede4f809cdc8ab55c6ce549c6db43da6b5083f738",
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "core/opportunities.py": "329f5691d1b8a37df569159b10a942caca8b9a36b1f7e029254c50f86dbbc622",
    "data/feeds.py": "46861352a027baf4e3cc9ce306a3cdf8c3bccf65545288e64b8b97a51e8a1596",
}
READERS = {
    "before": {
        "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
        "data/market_checks.py": "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    },
    "strict": {
        "data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
        "data/market_checks.py": "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b",
    },
}
ORDER = {
    "main.py": ['"--limit", default=3', "1 <= args.limit <= 6"],
    "core/supervisor.py": ["while not stopped():", "await pipeline.live_cycle(feeds, stopped, limit)",
                           "delay = (next_delay(", "await pause(delay)", "async with MarketFeeds() as feeds:",
                           "await serve(pipeline, feeds, stopped, interval, limit)"],
    "data/feeds.py": ["n = max(0, min(limit, 6))", "class MarketFeeds:", "self.client = market_client(",
                      "await public_leads(self.client", "async def scan(self, held: list[str], limit: int = 3)",
                      "_rotate(full, min(limit, 6)", "ranked = _shortlist(remaining, limit",
                      "batch.candidates = [self.context.apply(c) for c in inspected if 0 <= now - c.observed_at <= MAX_AGE]"],
    "core/opportunities.py": ["return max(5., interval - elapsed)", "def quote_order(",
                              'i in deferred or c.source != "live" or c.migration_verified is False',
                              "or rug_issues(c, now) or not recent_sale(c, now)", "return False, -1, False",
                              "ready = trigger(c) == ENTRY_READY", "market and ready and not migration_problem(c, now)",
                              "not warning(c) and c.mint not in issuer_warnings", "ready, not market and dev_complete(c, now)",
                              "volume_complete(c, now) and volume_signal(c)", "fresh(c.flow_at, now, MAX_AGE) and accumulation_signal(c)",
                              "c.migration_verified is True", "return front, score, ready",
                              "sorted(range(len(candidates)), key=priority, reverse=True)"],
    "core/pipeline.py": ["def deferred_quotes(", 'book.get("armed") is not True or book.get("reference_only")',
                         "return set()", "cycle % 5 == 0", "def chart_blocks_entry(", 'not book.get("reference_only")',
                         "async def _routes(", "rug_issues(token, time.time()) or token.migration_verified is False",
                         "not recent_sale(token, time.time())", 'book.get("halt_until") or book.get("stale")',
                         "chart_blocks_entry(token, book)", "elif defer:", "plan = make_plan(token, book)",
                         'not book.get("reference_only")', "preview=True", "narrow_bridge=True",
                         "return await enrich_quotes(client, token, plan)", "tokens, social_status, sizes, _ = await asyncio.gather(",
                         "book = self.account.voting_snapshot()", "quote_time = clock()", "deferred = set() if market else deferred_quotes(",
                         "order = (quote_order(tokens, deferred", "if self.watching", "else list(range(len(tokens)))",
                         "routed = await asyncio.gather(*(self._routes(client, tokens[i], book, defer=i in deferred)",
                         "for i in order", "for i, token in zip(order, routed):", "tokens[i] = token", "ballots = await asyncio.gather(",
                         "limit: int = 3", "batch = await feeds.scan(self.account.held(), limit)",
                         "candidates, checks = await screen(", "feeds.client, batch.candidates, self.cycle,",
                         'bool(self.account.snapshot().get("authorized")), True)', "await self.process(batch, client=feeds.client"],
    "data/entry_quotes.py": ["_GAP = 2.1", "_BATCH_SECONDS = 20", "_LEG_SECONDS = 4.5",
                             "lock: asyncio.Lock = field(default_factory=asyncio.Lock)", "next_alternate: float = 0",
                             "_PACING: WeakKeyDictionary = WeakKeyDictionary()", "async def public_leads(",
                             "pace = _PACING.setdefault(client, _Pace())", "pace.lock.locked()", "async with pace.lock:",
                             "pace.due = time.monotonic() + _GAP", "async def _leg(",
                             'time.monotonic() < _COOL.get(client, {}).get("api.jup.ag", 0)',
                             "wait = pace.due - time.monotonic()", "await asyncio.sleep(wait)",
                             "pace.due = time.monotonic() + _GAP", "at = time.time()", "if preview_point:",
                             "await _request(client", "return at, minimum, impact",
                             'await _request(client, "GET", QUOTE', "except _BridgeMismatch as exc:",
                             "start = max(now, pace.due)", "impact > MAX_SLIPPAGE_PCT", "alternate or now < pace.next_alternate",
                             "start + (2 if entry is None else 1) * _LEG_SECONDS > deadline",
                             "latest_age = 12 - (start - now) - _LEG_SECONDS",
                             "pace.next_alternate = now + _BATCH_SECONDS", "return await _leg(client, pace, c, src, dst, raw",
                             "async def enrich_quotes(", "pace = _PACING.setdefault(client, _Pace())",
                             "deadline = time.monotonic() + _BATCH_SECONDS", "async with asyncio.timeout(_BATCH_SECONDS), pace.lock:",
                             "at, tokens, impact = await _leg(", "if impact > MAX_SLIPPAGE_PCT:",
                             'leg = "exit"', "back_at, back, reverse_impact = await _leg(",
                             "if not at <= back_at <= now <= at + 12:", "except TimeoutError:"],
    "data/market_checks.py": ["_COOL: WeakKeyDictionary = WeakKeyDictionary()", "async def _request(",
                              "state = _COOL.setdefault(client, {})", "async with asyncio.timeout(4.5)",
                              "if r.status_code == 429:", "state[parsed.host]", "if r.status_code in (401, 403, 451)",
                              "async def screen(", "if viable and not wallet_active and not plan_quotes:",
                              "preview = await round_trip("],
}


def example():
    # Three eligible rows, ordinary watch mode. A and C tie. B has the higher score.
    keys = [(False, 3, True), (False, 4, False), (False, 3, True)]
    queue = sorted(range(3), key=keys.__getitem__, reverse=True)
    assert queue == [1, 0, 2]
    # Simultaneous starts, no carry-in wait, 3.5 s per successful response.
    # Each leg fits 4.5 s and each pair fits 12 s. The third pair does not fit
    # its original 20 s budget. Assume lock arrival follows the priority order.
    duration = 3500
    assert 2100 < duration < 4500 and 2 * duration < 12000
    finish = [(i + 1) * 2 * duration for i in range(3)]
    assert finish == [7000, 14000, 21000]
    assert finish[-1] - duration < 20000 < finish[-1]
    restored = [None] * 3
    for idx, t in zip(queue, finish):
        restored[idx] = "complete" if t <= 20000 else "exit timeout"
    assert restored == ["complete", "complete", "exit timeout"]
    return dict(illustration_only=True, priority_indexes=queue, latency_ms=duration,
                unconstrained_finish_ms=finish, by_input_index=restored, complete_with_reset_deadlines=3)


def check():
    anchors = 0
    for version in READERS:
        for file, pin in (COMMON | READERS[version]).items():
            data = (SCREEN / version / file).read_bytes()
            assert sha256(data).hexdigest() == pin, (version, file)
            code = data.decode("utf8")
            pos = 0
            for phrase in ORDER[file]:
                found = code.find(phrase, pos)
                assert found >= 0, (version, file, phrase)
                pos = found + len(phrase)
                anchors += 1
    return dict(source_pins=14, ordered_source_checks=anchors, default_candidates=3, allowed_limits=[1, 6],
                priority="Watching sorts stably by front, score, then trigger readiness descending. Deferred, non-live, migration-failed, rug-flagged or recent-sale-missing rows tie last. Non-watching preserves input order. Results return to input indexes before voting.",
                score="Trigger ready, creator evidence outside the market roster, volume signal with complete data, fresh accumulation signal, verified migration. Front requires market roster, ready trigger, clean migration and no issuer warning.",
                prechecks="Safety or explicit migration failure, absent recent sale, unavailable or full account, chart block, deferral, then sizing. Reference-only bypasses vote and chart deferrals and the funded routing branch.",
                client="MarketFeeds reuses one client until shutdown. Public leads share pacing. Price checks can leave a host cooldown. plan_quotes=True suppresses the separate fixed round trip.",
                seconds=dict(start_gap=2.1, leg_timeout=4.5, pair_age=12, candidate_timeout=20, alternate_cooldown=20),
                concurrency="Each eligible task starts its own timeout before waiting on the shared lock. Buy, sale and any eligible alternate stay together. Carry due, host cooldown and next_alternate across rows on the same client.",
                caveat="Static launch priority does not establish actual lock acquisition, arrival times, retries, responses or live worker count.",
                example=example())


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
