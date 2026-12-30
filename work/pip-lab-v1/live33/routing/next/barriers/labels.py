"""PIP-465. Frozen amended status-label replay with synthetic outcomes.

No application imports, files, sockets, clocks or settings are used at replay.
The bodies of describe, clear_quote, _time and summarize_quotes come from
the stage. Only the incomplete-pair branch of quote_problem is reached. The
route projection omits mock tokens and optional funded preview processing,
replacing awaits with synchronous calls to an inert, counting supplier.
"""
from __future__ import annotations

import math
from types import SimpleNamespace as NS

# core/pipeline.py  77737d66c072f5e172bfbb0552cef53ab3a2863198219df360a08217476f6731
# agents/proof.py  74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b
# core/evidence_status.py  db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9
# core/quote_monitor.py  d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b
# data/entry_quotes.py  2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c
# core/models.py  b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a

DEFAULTS = {'quote_check': '', 'quote_status': '', 'quote_full': False}

QUOTE_TTL = 60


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
    if client is None:
        pair_times.append({'quote_coverage': False, 'quote_check': 'not checked', 'quote_status': 'Quote skipped · public reader unavailable'})
    else:
        pair_times.append({'quote_at': token.quote_at, 'exit_quote_at': token.exit_quote_at} if scan.get('quote_coverage') is True else {})
    return scan | pair_times[0]


def clear_quote(c: Candidate, reason: str) -> Candidate:
    """Remove both legs together so a failed refresh never leaves reusable data."""
    return replace(c, quote_at=None, exit_quote_at=None, entry_quote_raw=None, tokens_quote_raw=None, return_quote_raw=None, impact_pct=None, quote_pool='', quote_mint_in_scope='', quote_full=False, quote_usdc_price=None, quote_status=reason)


def quote_problem(c: Candidate, p: Plan, now: float) -> str:
    if c.quote_full is not True or c.quote_status != 'verified':
        return c.quote_status if c.quote_status and c.quote_status != 'verified' else 'Missing full entry and exit quotes'
    raise AssertionError('Only incomplete pairs in this diagnostic')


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


# Inert signals and suppliers for the extracted functions above.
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
    return NS()


def enrich_quotes(client, token, plan):
    client.calls += 1
    raise TimeoutError("synthetic reader failure")


def _row(kind):
    client = None if kind == "bypass" else NS(calls=0)
    token = NS(kind=kind, source="live", migration_verified=True, dev_at=None, dev_status="",
               dev_rugs=0, dev_dumps=0, volume_status="", volume_median_5m=None,
               x_status="synthetic", tg_status="synthetic", x_link="", tg_link="",
               tg_members=None, tg_public_status="", notes=(), **DEFAULTS)
    book = dict(reference_only=kind == "safety", stale=kind == "account")
    routed = _routes(None, client, token, book, defer=kind in ("deferred", "fixed"))
    raw = dict(source="live", cycle=17664, at=1000.0, reference_only=book["reference_only"],
               **describe(routed, NS(), 1000.0))
    published = _published(client, routed, raw)
    return raw, published, 0 if client is None else client.calls


def _counts(rows):
    summary = summarize_quotes(dict(mode="live", paper=False, cycle=17664, at=1001.0, scans=rows))
    if summary["complete"] != 0 or summary["fresh_until"] != 0:
        raise AssertionError("An incomplete pair gained coverage")
    return [summary[k] for k in ("skipped", "requested", "failed")]


def check():
    cases = {"baseline": ["safety"] * 3, "deferred": ["deferred"], "fixed": ["fixed"],
             "chart": ["chart"], "bypass": ["bypass"], "sale": ["sale"],
             "account": ["account"], "preparation": ["preparation"], "reader": ["reader"]}
    mismatches, published_mismatches = [], []
    counts = {}
    labels = {}
    for case, kinds in cases.items():
        raw, published, calls = zip(*(_row(k) for k in kinds))
        if sum(calls) != int(case == "reader"):
            raise AssertionError(f"Unexpected supplier calls for {case}")
        expected = [len(kinds)-sum(calls), sum(calls), sum(calls)]
        counts[case] = _counts(list(published))
        labels[case] = published[0]["quote_status"]
        if _counts(list(raw)) != expected:
            mismatches.append(case)
        if counts[case] != expected:
            published_mismatches.append(case)
        if case == "bypass" and raw[0]["quote_status"] != "Missing full entry and exit quotes":
            raise AssertionError("Missing client control no longer exercises raw label ambiguity")
    if mismatches != ["bypass"] or published_mismatches:
        raise AssertionError("Unexpected raw or published differences")
    if labels["reader"] != "Indicative route unavailable" or labels["baseline"] != (
            "Quote skipped after a failed safety check"):
        raise AssertionError("Unexpected route labels")
    if not all(labels[k].startswith("Quote deferred ") for k in ("chart", "deferred", "fixed")):
        raise AssertionError("Deferral reason missing")
    return dict(cases=len(cases), raw_mismatches=mismatches, published_mismatches=published_mismatches,
                counts=counts, labels=labels)
