"""Synthetic, client-free tests of which exclusions and warnings a report can support."""
from datetime import datetime, timezone
from dataclasses import replace
from collections import Counter
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import runpy
import time


def _pinned():
    root = Path(__file__).resolve().parents[3]
    pins = {
        "validation/eight/issuer.py": "2767d2e1f95068a4f9d6ba022761798112fe6c6ee37fc2518bd2127bf26bf4f7",
        "execution/screen/public_safety.py": "ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9",
        "operator/trial03/data/evidence.py": "3bcaf8eabb82ac15178cbd616a6b300d02aee6adf16ed8da49e578bc3903f40b",
        "operator/trial03/data/feeds.py": "0d1c448dc3fc08cda11ae348a62c313fdb02c5df9d76a1cced68a4cbf4bfaf03",
        "operator/trial03/data/creator.py": "53268d07fd61e51f15ef632a4fa7ac0a5cc05f4f93df5983847ec707d3188438",
    }
    for rel, expected in pins.items():
        assert sha256((root / rel).read_bytes()).hexdigest() == expected
    return runpy.run_path(str(root / "validation/eight/issuer.py"))["report_warnings"]


def _distinct(evidence):
    """No signing, address resolution, live input or report lookup. All rows invented."""
    at = 1_700_000_000
    mint, pool, quote, original, alternative, external, prior = (
        "1" * 31 + n for n in "2345678")

    def observe(seller, creator, alias="", volume="1"):
        rows = []
        for i in range(5):
            sale = i == 4
            stamp = datetime.fromtimestamp(at - 5 + i, timezone.utc).isoformat()
            fields = dict(tx_hash="1" * 63 + str(i + 2), block_timestamp=stamp,
                          tx_from_address=seller if sale else external,
                          from_token_address=mint if sale else quote,
                          to_token_address=quote if sale else mint, kind="sell" if sale else "buy",
                          from_token_amount="1", to_token_amount="1", is_anomalous=False,
                          volume_in_usd=volume if sale else "1", pool_address=pool)
            rows.append(dict(id=str(i), attributes=fields))
        first, second = {}, {}
        tape, _ = evidence._tape(rows, mint, creator, set(), at, first, pool=pool,
                                 quote=quote, alias=alias, alias_sales=second if alias else None)
        counted = tape["seller_wallets"]
        assert tape["flow_at"] == at - 1
        assert tape["sale_at"] == (at - 1 if counted else None)
        return counted, bool(evidence._sale_expiry(first)), bool(evidence._sale_expiry(second))

    assert observe(original, original) == (0, False, False)
    assert observe(external, original) == (1, False, False)
    assert observe(alternative, original) == (1, False, False)
    # An unsupported substitution fabricates an outside seller from the original.
    assert observe(original, alternative) == (1, False, False)
    assert observe(original, alternative, original) == (0, False, False)
    assert observe(alternative, alternative, original) == (0, False, False)
    assert observe(external, alternative, original) == (1, False, False)
    assert observe(original, alternative, original, "250") == (0, False, True)
    assert observe(alternative, alternative, original, "250") == (0, True, False)

    report_warnings = _pinned()
    c = SimpleNamespace(mint=mint, creator=original, audit_at=at - 1)
    report = dict(mint=mint, creator=original, rugged=False, dumped=False)

    def previous(**changes):
        return report_warnings(c, report | changes, at, history=evidence._history,
                               warning=lambda _: False)

    conflict = dict(mint=mint, creator=alternative, dumped=True)
    sibling = dict(mint=prior, creator=original, rugged=True, dumped=True)
    assert previous(creator=alternative) is None
    assert previous(dumped=1) == dict(hold=True, rug=False, sold=False)
    assert previous(creatorTokens=[conflict]) == dict(hold=False, rug=False, sold=False)
    assert previous(creatorTokens=[sibling, conflict, None, sibling | {"dumped": False}]) == (
        dict(hold=True, rug=True, sold=True))
    assert previous(creatorTokens=[sibling], dumped="unsure") == (
        dict(hold=True, rug=True, sold=True))
    return dict(sale_checks=9, previous_checks=5, unsafe_replacement_counts_original=True,
                same_mint_conflict_missing_in_previous=True, independent_signer_proven=False)


async def check(api):
    """Only the caller's isolated project child is needed. All HTTP is MockTransport."""
    import httpx
    from data import evidence
    root = Path(__file__).resolve().parents[3]
    assert Path(evidence._tape.__code__.co_filename).resolve() == root / "operator/trial03/data/evidence.py"
    results = _distinct(evidence)
    fixtures = runpy.run_path(str(root / "execution/sixty/stop_gap/reports.py"))
    base = fixtures["_BASE"]
    reported = fixtures["make_report"]()["creator"]
    token = fixtures["candidate"](time.time())
    sharing = api.sharing_address(token.mint)
    offcurve = base["address"](176)
    other = base["address"](187)
    assert sharing and len({sharing, reported, offcurve, token.mint, token.pair, other}) == 6
    assert api._can_sign_launch(other) and api._can_sign_launch(reported)
    assert not api._can_sign_launch(offcurve)
    sibling = dict(mint=base["address"](184), creator=reported, dumped=True, rugged=True)
    conflict = dict(mint=token.mint, creator=offcurve, dumped=False, rugged=False)
    stats = Counter()

    async def screen(*, supplied=None, report=None, cache=None, duplicate=False):
        if cache is None:
            cache = {}
        def edit(label, data):
            if label == "rug":
                return data | (report or {})
        handler = base["Fixture"](edit=edit)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler),
                                     trust_env=False, headers={"Accept-Encoding": "identity"}) as client:
            candidates = [supplied or fixtures["candidate"](time.time())]
            if duplicate:
                candidates.insert(0, fixtures["candidate"](time.time()))
            rows = await api.screen(client, candidates, position=1,
                                    cycle_started=time.monotonic(), warnings=cache)
        assert len(rows) == len(candidates)
        if duplicate:
            assert all(r.reason == "duplicate_mint" and r.proof is None for r in rows)
        row = rows[-1]
        assert not row.flags["creator_history"]
        if row.reason != "ready":
            assert row.proof is None
        stats[row.reason] += 1
        return row, handler.calls

    original_cache = {}
    clean, _ = await screen(cache=original_cache)
    assert clean.reason == "ready" and clean.candidate.creator == reported
    seen = time.time()
    sale = replace(clean.candidate, flow_at=seen, sale_at=seen-1, seller_wallets=1)
    assert api.retain_tape(clean, sale, warnings=original_cache).reason == "ready"
    assert api.retain_tape(clean, sale, warnings={}).reason == "issuer_scope_unknown"
    assert api.retain_tape(clean, replace(sale, creator=offcurve),
                           warnings={}).reason == "market_mismatch"
    for name, supplied, report in (
        ("sharing", None, {"creator": sharing}),
        ("offcurve", None, {"creator": offcurve}),
        ("preexisting", replace(token, creator=offcurve), {}),
        ("other_valid_identity", replace(token, creator=other), {}),
        ("same_mint_conflict", None, {"creatorTokens": [conflict]}),
    ):
        row, trace = await screen(supplied=supplied, report=report)
        assert row.reason in {"issuer_alias_unresolved", "issuer_scope_unknown", "issuer_warning"}, (
            name, row.reason)
        assert all(call == "rug" for call in trace)
        assert api.retain_tape(row, sale, warnings={}).reason == "prior_hold"

    # Distinguish a changed identity from the adjacent same-identity control.
    same, _ = await screen(supplied=replace(token, creator=reported))
    assert same.reason == "ready"
    changed, trace = await screen(report={"creator": other}, cache=original_cache)
    assert changed.reason == "issuer_alias_unresolved" and trace == ["rug"]
    assert api.retain_tape(clean, sale, warnings=original_cache).reason == "issuer_alias_unresolved"

    # Ambiguous or contradictory material must not erase other exact positive facts.
    for name, report, flags in (
        ("mixed_flags", dict(rugged=True, dumped="false"), (True, False)),
        ("mixed_sibling", dict(dumped="false", creatorTokens=[None, sibling]), (True, True)),
        ("conflict_first", dict(creatorTokens=[conflict, sibling]), (True, True)),
        ("conflict_last", dict(creatorTokens=[sibling, conflict]), (True, True)),
        ("duplicate_then_false", dict(creatorTokens=[
            sibling, sibling | {"rugged": False, "dumped": False}, None]), (True, True)),
    ):
        cache = {}
        row, trace = await screen(report=report, cache=cache)
        assert row.reason != "ready" and trace == ["rug"], (name, row.reason)
        bucket = cache[token.mint]
        assert (bool(bucket.rugs), bool(bucket.sales)) == flags, (name, "positive discarded")
        assert bucket.rugs <= 1 and bucket.sales <= 1
        # Even a previously ready tape handoff must honor a later known warning.
        assert api.retain_tape(clean, sale, warnings=cache).reason == "adverse_warning"
        held, trace = await screen(cache=cache)
        assert held.reason == "adverse_warning" and not trace, name
        assert (bool(held.candidate.dev_rugs), bool(held.candidate.dev_dumps)) == flags
    cache = {}
    prior = replace(token, dev_rugs=3, dev_dumps=2)
    held, trace = await screen(supplied=prior, cache=cache, report={"creator": offcurve})
    assert held.reason == "adverse_warning" and not trace
    assert held.candidate.dev_rugs >= 3 and held.candidate.dev_dumps >= 2
    assert cache[token.mint].rugs and cache[token.mint].sales

    # The earlier first result is preserved in First.md and the sealed original.
    # Repeat calls here are only a memory check. Enrollment never reopens a slot.
    original = root / "execution/sixty/Initial.txt"
    assert sha256(original.read_bytes()).hexdigest() == (
        "f2c68f49a02d8043afb3bb8294b7ee3019ff6524a2fbf108fb02ea6e360bacf4")
    for duplicate, fields, flags in (
        (False, dict(contract_safe=False, dev_dumps=2), (False, True)),
        (False, dict(migration_verified=False, dev_rugs=2), (True, False)),
        (True, dict(dev_dumps=3), (False, True)),
        (True, dict(dev_rugs=2, creator=other), (True, False)),
    ):
        cache = {}
        initial, trace = await screen(supplied=replace(token, **fields), cache=cache,
                                      duplicate=duplicate)
        assert not trace and initial.reason == ("duplicate_mint" if duplicate else "prior_refusal")
        assert (bool(cache[token.mint].rugs), bool(cache[token.mint].sales)) == flags
        later, trace = await screen(cache=cache)
        assert not trace and later.reason == "adverse_warning"
        assert (bool(later.candidate.dev_rugs), bool(later.candidate.dev_dumps)) == flags
    results.update(screen_calls=sum(stats.values()), screen_reasons=dict(stats),
                   warning_retention_sequences=5, alias_holds=6, early_branch_repairs=4,
                   prior_refused_before_lookup=True, external_calls=0)
    return results
