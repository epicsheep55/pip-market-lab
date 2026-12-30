"""PIP-465. Third status-label replay with synthetic supplied and missing pairs.

No application imports, files, sockets, clocks or settings are used at replay.
The bodies of describe, clear_quote, _time and summarize_quotes come from
the stage. The full quote_problem function checks the injected pair. The
route projection omits mock tokens and optional funded preview processing,
replacing awaits with synchronous calls to an inert, counting supplier.
"""
from __future__ import annotations

import math
from decimal import Decimal
from types import SimpleNamespace as NS

# core/pipeline.py  bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1
# agents/proof.py  74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b
# core/evidence_status.py  db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9
# core/quote_monitor.py  d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b
# data/entry_quotes.py  2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c
# core/models.py  b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a
# agents/common.py  5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1
# tests/test_chart_budget_next.py  6a0c510fca348a62629feea8aff9e2cd587247647a863ac744841f073fa94b8e

DEFAULTS = {'quote_check': '', 'quote_status': '', 'quote_full': False}

QUOTE_TTL = 60


MAX_SLIPPAGE_PCT = 1.0


def number(x: object, low: float=0, high: float=1e+20) -> bool:
    return type(x) in (int, float) and low <= x <= high


def fresh(stamp, now: float, limit: int) -> bool:
    return number(stamp) and 0 <= now - stamp <= limit


def count(x, minimum=0, maximum=1000000000) -> bool:
    return type(x) is int and minimum <= x <= maximum


CHART_DEFERRED = 'Quote deferred · required Sniper chart check failed'


def _routes(self, client, token: Candidate, book: dict, *, defer=False) -> Candidate:
    if client is None or token.source != 'live':
        return token
    reason = ''
    if rug_issues(token, time.time()) or token.migration_verified is False:
        reason = 'Quote skipped after a failed safety check'
    elif not recent_sale(token, time.time()):
        reason = 'Quote skipped · no verified recent independent sale'
    elif book.get('halt_until') or book.get('stale') or len(book.get('positions', ())) >= 3:
        reason = 'Quote skipped · account is unavailable or full'
    elif chart_blocks_entry(token, book):
        reason = CHART_DEFERRED
    elif defer:
        reason = 'Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass' if unreachable(token) else 'Quote deferred · at least three independent checks cannot pass'
    else:
        reading = False

        def check(**options):
            nonlocal reading
            reading = True
            return enrich_quotes(client, token, plan, **options)
        try:
            plan = make_plan(token, book)
            return check()
        except Exception:
            reason = 'Indicative route unavailable' if reading else 'Quote skipped · route preparation unavailable'
    return clear_quote(token, reason)


def _published(client, token, scan):
    pair_times = []
    if client is None and scan.get('quote_status') == 'Missing full entry and exit quotes':
        pair_times.append({'quote_check': 'not checked', 'quote_status': 'Quote skipped · public reader unavailable'})
    else:
        pair_times.append({'quote_at': token.quote_at, 'exit_quote_at': token.exit_quote_at} if scan.get('quote_coverage') is True else {})
    return scan | pair_times[0]


def clear_quote(c: Candidate, reason: str) -> Candidate:
    """Remove both legs together so a failed refresh never leaves reusable data."""
    return replace(c, quote_at=None, exit_quote_at=None, entry_quote_raw=None, tokens_quote_raw=None, return_quote_raw=None, impact_pct=None, quote_pool='', quote_mint_in_scope='', quote_full=False, quote_usdc_price=None, quote_status=reason)


def quote_problem(c: Candidate, p: Plan, now: float) -> str:
    """Two legs in one pool. Never reuse quotes after a size or route change."""
    if c.quote_full is not True or c.quote_status != 'verified':
        return c.quote_status if c.quote_status and c.quote_status != 'verified' else 'Missing full entry and exit quotes'
    if not c.pair or not c.mint or c.quote_pool != c.pair or (c.quote_mint_in_scope != c.mint):
        return 'Token or pool differs from the quote'
    if not fresh(c.quote_at, now, QUOTE_TTL):
        return 'Entry quote expired or missing'
    if not fresh(c.exit_quote_at, now, QUOTE_TTL):
        return 'Exit quote expired or missing'
    if not 0 <= c.exit_quote_at - c.quote_at <= 12:
        return 'Entry and exit quotes do not belong to one check'
    if not all((count(x, 1, 2 ** 64 - 1) for x in (c.entry_quote_raw, c.tokens_quote_raw, c.return_quote_raw))):
        return 'Missing quantity for a full sale'
    if not number(p.amount, 1e-06) or Decimal(str(p.amount)) * 1000000 != c.entry_quote_raw:
        return 'Quoted size changed'
    if not number(c.impact_pct, 0, 100):
        return 'Unknown price impact'
    if c.quote_usdc_price is not None and (not number(c.quote_usdc_price, 0.995, 1.005)):
        return 'Invalid USDC price for this quote'
    return ''


def describe(c: Candidate, p: Plan, now: float) -> dict:
    x, tg = (social_complete(c, now, key) for key in ('x', 'tg'))
    tg = tg and c.tg_forwarded is not None and (c.x_at is None or c.tg_x_copies is not None)
    dev = dev_complete(c, now)
    route = quote_problem(c, p, now)
    migration_issue = migration_problem(c, now)
    volume = volume_complete(c, now)
    quote = c.quote_check or 'not checked'
    if not route:
        quote = f"{('Jupiter' if c.source == 'live' else 'Demo')} · {c.entry_quote_raw / 1000000.0:.2f} → {c.return_quote_raw / 1000000.0:.6f} USDC min, before network costs"
        if c.source == 'live':
            impact = f'{c.impact_pct:.3f}%' if c.impact_pct <= MAX_SLIPPAGE_PCT else f'above {MAX_SLIPPAGE_PCT:g}%'
            quote += f' · Highest impact {impact}'
    dev_status = c.dev_status or ('Prior history checked' if dev else 'Creator history incomplete')
    if c.dev_rugs or c.dev_dumps:
        scope = 'on a prior launch' if 'prior mint' in dev_status or 'prior launches flagged' in dev_status else 'on this launch' if 'on this mint' in dev_status else 'during the review'
        flags = 'rug and sale' if c.dev_rugs and c.dev_dumps else 'rug' if c.dev_rugs else 'sale'
        dev_status = f'Adverse creator activity · {flags} flag {scope}'
        if 'confirmed warning retained' in (c.dev_status or ''):
            dev_status += ' · other checks incomplete'
    if c.dev_at and (not dev) and (not (c.dev_rugs or c.dev_dumps)):
        dev_status = 'Creator evidence incomplete or expired'
    volume_status = c.volume_status or 'Waiting for earlier 5m windows'
    if not volume and c.volume_median_5m is not None:
        volume_status = '5m baseline ready, recent wallet flow missing'
    return {'dev_coverage': dev, 'dev_status': dev_status, 'social_coverage': x and tg, 'x_coverage': x, 'tg_coverage': tg, 'x_status': c.x_status if c.x_status not in ('', 'off') else 'activity observed' if x else _default('x'), 'tg_status': c.tg_status if c.tg_status not in ('', 'off') else 'activity observed' if tg else _default('tg'), 'x_link': c.x_link, 'tg_link': c.tg_link, 'tg_members': c.tg_members, 'tg_public_status': c.tg_public_status, 'migration_coverage': not migration_issue, 'migration_status': migration_issue or c.migration_status or 'Verified', 'quote_coverage': not route, 'quote_status': route or 'Two-way quote checked', 'volume_coverage': volume, 'volume_status': volume_status, 'quote_check': quote, 'market_context': next((s for s in c.notes if s.startswith('Binance Web3 · context only · ')), '')}


def _time(value):
    return type(value) in (int, float) and 0 < value < 253402300800 and math.isfinite(value)


def summarize_quotes(status):
    """Count screened candidates, not HTTP calls. Rebuild from per-row observations.

    The two clocks are private status metadata. A complete pair was observed at
    review time. Its deadline is never extended to the ballot or publication time.
    The latest deadline says only that at least one candidate still has a pair.
    """
    if type(status) is not dict or status.get('mode') != 'live' or status.get('paper') is not False:
        return {}
    cycle, at, scans = (status.get(k) for k in ('cycle', 'at', 'scans'))
    if type(cycle) is not int or not 0 < cycle < 2 ** 53 or (not _time(at)) or (type(scans) is not list) or (len(scans) > 6):
        return {}
    skipped = complete = 0
    until = 0
    for row in scans:
        if type(row) is not dict or row.get('source') != 'live' or type(row.get('cycle')) is not int or (row['cycle'] != cycle) or (not _time(row.get('at'))) or (row['at'] > at) or (type(row.get('quote_coverage')) is not bool) or (type(row.get('quote_status')) is not str) or (not row['quote_status']):
            return {}
        label = row['quote_status']
        begin, end = (row.get('quote_at'), row.get('exit_quote_at'))
        if row['quote_coverage']:
            if label != 'Two-way quote checked' or not _time(begin) or (not _time(end)) or (not 0 <= end - begin <= 12) or (not end <= row['at'] <= begin + QUOTE_TTL):
                return {}
            complete += 1
            until = max(until, begin + QUOTE_TTL)
        elif label == 'Two-way quote checked' or begin is not None or end is not None:
            return {}
        elif label.startswith(('Quote skipped ', 'Quote deferred ')):
            skipped += 1
    requested = len(scans) - skipped
    return {'cycle': cycle, 'at': at, 'skipped': skipped, 'requested': requested, 'failed': requested - complete, 'complete': complete, 'fresh_until': until}


# Pure fixture inputs. Never use a token identifier, route source or app client.
time = NS(time=lambda: 1000.0)
social_complete = dev_complete = volume_complete = lambda *_: False
migration_problem = lambda *_: "synthetic"
chart_blocks_entry = lambda c, book: c.kind == "chart"
rug_issues = lambda c, now: c.kind == "safety"
recent_sale = lambda c, now: c.kind != "sale"
unreachable = lambda c: c.kind == "fixed"


def replace(c, **updates):
    return NS(**(vars(c) | updates))


def make_plan(token, book):
    if token.kind == "preparation":
        raise ValueError("synthetic preparation failure")
    return NS(amount=0.50)


def supplied(token):
    return replace(token, quote_status="verified", quote_full=True, quote_pool=token.pair,
                   quote_mint_in_scope=token.mint, quote_at=998.0, exit_quote_at=999.0,
                   entry_quote_raw=500000, tokens_quote_raw=100, return_quote_raw=498000,
                   impact_pct=0.1, quote_usdc_price=0.9998)


def enrich_quotes(client, token, plan):
    client.calls += 1
    if token.kind == "good":
        return supplied(token)
    if token.kind == "expired":
        return replace(supplied(token), quote_at=938.0, exit_quote_at=939.0)
    if token.kind == "wrong_size":
        return replace(supplied(token), entry_quote_raw=500001)
    raise TimeoutError("synthetic reader failure")


def _row(kind, injected):
    # In the staged chart regression, process has no client and the patched
    # route function supplies an inner reader. Distinguish those two layers.
    inner = None if kind == "bypass" else NS(calls=0)
    outer = None if injected else inner
    token = NS(kind=kind, source="live", migration_verified=True, dev_at=None, dev_status="",
               dev_rugs=0, dev_dumps=0, volume_status="", volume_median_5m=None,
               mint="fixture", pair="pool", x_status="synthetic", tg_status="synthetic",
               x_link="", tg_link="", tg_members=None, tg_public_status="", notes=(), **DEFAULTS)
    if injected:
        token = supplied(token)
    book = dict(reference_only=kind == "safety", stale=kind == "account")
    routed = _routes(None, inner, token, book, defer=kind in ("deferred", "fixed"))
    raw = dict(source="live", cycle=17664, at=1000.0, reference_only=book["reference_only"],
               **describe(routed, NS(amount=0.50), 1000.0))
    published = _published(outer, routed, raw)
    if kind == "bypass":
        if raw["quote_status"] != "Missing full entry and exit quotes":
            raise AssertionError("Bypass did not begin with a missing pair")
        if published["quote_status"] != "Quote skipped · public reader unavailable":
            raise AssertionError("Missing reader was not marked skipped")
    elif raw["quote_status"] != published["quote_status"]:
        raise AssertionError(f"An explicit observation was overwritten for {kind}")
    if published["quote_coverage"] is not (kind == "good"):
        raise AssertionError(f"Invalid coverage for {kind}")
    return raw, published, 0 if inner is None else inner.calls


def _summary(rows):
    return summarize_quotes(dict(mode="live", paper=False, cycle=17664, at=1001.0, scans=list(rows)))


def check():
    cases = {"baseline": ["safety"] * 3, "deferred": ["deferred"], "fixed": ["fixed"],
             "chart": ["chart"], "bypass": ["bypass"], "sale": ["sale"],
             "account": ["account"], "preparation": ["preparation"], "reader": ["reader"],
             "bypass_duplicate": ["bypass", "bypass"],
             "injected_valid": ["chart", "good"], "injected_reverse": ["good", "chart"],
             "injected_expired": ["expired"], "injected_wrong_size": ["wrong_size"]}
    raw_mismatches, published_mismatches = [], []
    counts, labels, injected = {}, {}, {}
    for case, kinds in cases.items():
        patch = case.startswith("injected_")
        raw, published, calls = zip(*(_row(k, patch) for k in kinds))
        requested = sum(k in ("good", "expired", "wrong_size", "reader") for k in kinds)
        complete = kinds.count("good")
        if sum(calls) != requested:
            raise AssertionError(f"Wrong fixture reader count in {case}")
        expected = dict(cycle=17664, at=1001.0, skipped=len(kinds)-requested,
                        requested=requested, complete=complete, failed=requested-complete,
                        fresh_until=1058.0 if complete else 0)
        # The untouched describe result does not include pair clocks. For a
        # fair pre-overlay comparison, supply those clocks only on valid rows.
        with_times = [r | {k: p[k] for k in ("quote_at", "exit_quote_at") if k in p}
                      for r, p in zip(raw, published, strict=True)]
        if _summary(with_times) != expected:
            raw_mismatches.append(case)
        monitor = _summary(published)
        if monitor != expected:
            published_mismatches.append(case)
        counts[case] = [monitor[k] for k in ("skipped", "requested", "failed")]
        labels[case] = published[0]["quote_status"]
        if patch:
            injected[case] = dict(coverage=[r["quote_coverage"] for r in published],
                                  labels=[r["quote_status"] for r in published],
                                  complete=monitor["complete"], fresh_until=monitor["fresh_until"])
    if raw_mismatches != ["bypass", "bypass_duplicate"] or published_mismatches:
        raise AssertionError("Raw versus published results changed")
    if labels["reader"] != "Indicative route unavailable" or labels["baseline"] != (
            "Quote skipped after a failed safety check"):
        raise AssertionError("Unexpected route labels")
    return dict(cases=len(cases), raw_mismatches=raw_mismatches,
                published_mismatches=published_mismatches, counts=counts, labels=labels, injected=injected)
