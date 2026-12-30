"""Offline expiry diagnostics on anonymous release counts only. No observer imports."""
from hashlib import sha256
from pathlib import Path
from functools import lru_cache
from math import floor, ceil, isfinite, nextafter, inf
from struct import pack, unpack
import json

BASE = Path(__file__).resolve().parent
OP = BASE.parents[1] / 'operator'
PINS = {
    'First.json': 'ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517',
    'observe.py': 'acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d',
    'trial02/core/quote_monitor.py': 'd18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b',
    'trial02/agents/proof.py': '74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b',
    '../evidence_gate/gate.py': '4e1f6fb70cc85fe2527f1a83d2004cd5bfb935ef5c655ae612aca847662a88c9'
}


def require(ok):
    if not ok:
        raise ValueError('inconsistent clock evidence')


def first():
    for leaf, pin in PINS.items():
        require(sha256((OP / leaf).read_bytes()).hexdigest() == pin)
    row = json.loads((OP / 'First.json').read_bytes())
    require(row['counts']['complete'] == row['counts']['fresh_until_ms'] == 0)
    require(row['counts']['now_ms'] == ceil(row['at'] * 1000))
    return row


def real(bits):
    return unpack('>d', pack('>Q', bits))[0]


@lru_cache(None)
def possible(ms, operation):
    """Exact endpoints of binary64 instants that could round to this millisecond."""
    require(type(ms) is int and 0 < ms < 253402300800000)
    project = lambda x: operation(x * 1000)
    def lower(key):
        lo, hi = 0, unpack('>Q', pack('>d', 253402300800.0))[0]
        while lo < hi:
            middle = (lo + hi) // 2
            if project(real(middle)) < key:
                lo = middle + 1
            else:
                hi = middle
        return lo
    a, b = real(lower(ms)), real(lower(ms+1)-1)
    require(project(a) == ms == project(b))
    require(project(nextafter(a, 0)) < ms < project(nextafter(b, inf)))
    return a, b


def compare(deadline, when):
    if when is None:
        return 'unknown'
    if deadline[0] >= when[1]:
        return 'current'
    if deadline[1] < when[0]:
        return 'expired'
    return 'ambiguous'


def integer(x, limit=253402300800000):
    require(type(x) is int and 0 <= x < limit)
    return x


def extract(row):
    k = row['counts']
    i = integer(row['cycle'])
    n = integer(k['candidates'], 4)
    requested = integer(k['requested'], n+1)
    pairs = integer(k['complete'], requested+1)
    at = row['at']
    require(type(at) in (int, float) and isfinite(at) and 0 < at < 253402300800)
    obs = possible(k['now_ms'], ceil)
    require(at <= obs[1])
    end = integer(k['fresh_until_ms'])
    require((end > 0) == bool(pairs))
    coverage = row['row_counts']
    matched = integer(coverage.get('matched', 0), n+1)
    unmatched = integer(coverage.get('unmatched', 0), n+1)
    fresh = integer(coverage.get('fresh_rows', 0), pairs+1)
    require(fresh <= matched)
    deadline = possible(end, floor) if pairs else None
    if deadline:
        require(deadline[0] <= at + 60)
        deadline = deadline[0], min(deadline[1], at + 60)
    return dict(i=i, n=pairs, at=(at, at), obs=(max(obs[0], at), obs[1]),
                review_ms=k['now_ms'], until=end, expiry=deadline,
                fresh=fresh, matched_all=matched == n and not unmatched,
                projection=row.get('projected') is True)


def analyze(current, prior=None, after=None):
    i = current['i']
    r = dict(cycle=i, complete=current['n'], until_ms=current['until'], read_ms=current['review_ms'])
    if not current['n']:
        return dict(r, status='no_pair')
    expiry = current['expiry']
    f = current['fresh']
    complete = current['n']
    at_read = compare(expiry, current['obs'])
    coherent = (at_read != 'expired' or f == 0) and (at_read != 'current' or f > 0)
    read_known = current['matched_all'] and current['projection'] and coherent
    if after:
        require(after['i'] == i+1 and after['at'][0] >= current['at'][0])
        require(after['obs'][1] >= current['obs'][0])
    if prior:
        require(prior['i'] == i-1 and prior['at'][0] <= current['at'][0])
    def remaining(when):
        state = compare(expiry, when)
        if when is None:
            return None
        if state == 'expired':
            return [0, 0]
        lo = int(state == 'current')
        hi = f if read_known and when[0] >= current['obs'][1] else complete
        require(lo <= hi)
        return [lo, hi]
    start = tuple(v - 60 for v in expiry)
    require(tuple(v + 60 for v in start) == expiry)
    relation = 'unknown'
    if prior:
        if start[0] > prior['obs'][1]:
            relation = 'strictly_newer'
        elif start[1] <= prior['obs'][0]:
            relation = 'not_newer'
        else:
            relation = 'ambiguous'
    pub = after['at'] if after else None
    nxt = after['obs'] if after else None
    age_us = [max(0, floor((current['obs'][0] - start[1])*1_000_000)),
              ceil((current['obs'][1] - start[0])*1_000_000)]
    return dict(r, status='pair', observed_fresh_rows=f, fully_linked=read_known,
                latest_buy_age_us=age_us,
                ms_left=current['until'] - current['review_ms'],
                integer_gate=current['until'] >= current['review_ms'],
                row_review_valid_by_monitor=complete,
                latest_entry_vs_previous_read=relation,
                latest_publication=compare(expiry, current['at']), latest_read=at_read,
                next_publish_ms_left=(current['until']-ceil(pub[0]*1000)) if after else None,
                next_read_ms_left=(current['until']-after['review_ms']) if after else None,
                latest_at_deadline='inclusive', next_publication=remaining(pub),
                next_read=remaining(nxt), next_cycle=after['i'] if after else None)


def batch(rows, start):
    require(type(start) is int and all(type(i) is int and start <= i < start+12
                                      and rows[i]['i'] == i for i in rows))
    return [analyze(rows[i], rows.get(i-1), rows.get(i+1)) if i in rows else
            dict(cycle=i, status='missing') for i in range(start, start+12)]


def synthetic():
    base = 1798600000
    def fake(i, time, deadline, count, fresh):
        return extract(dict(cycle=i, at=time-.1, counts=dict(now_ms=ceil(time*1000),
            fresh_until_ms=floor(deadline*1000), candidates=2, requested=2, complete=count),
            row_counts=dict(matched=2, fresh_rows=fresh), projected=True))
    x = fake(101, base, base+9, 2, 2)
    y = fake(102, base+10, base+48, 1, 1)
    z = fake(103, base+20, 0, 0, 0)
    result = batch({101:x, 102:y, 103:z},101)
    require(result[0]['next_read'] == [0, 0] and result[1]['next_read'] == [1, 1])
    require(result[1]['latest_entry_vs_previous_read'] == 'not_newer')
    require(result[2]['status'] == 'no_pair')
    gap = batch({101:x, 103:z},101)
    require(gap[0]['next_read'] is None and gap[1]['status'] == 'missing')
    multi = analyze(x, after=fake(102, base+8, 0, 0, 0))
    require(multi['next_read'] == [1, 2])
    d = 1798600000.0279999
    t = nextafter(d, inf)
    tie = analyze(fake(101, t, d, 1, 0))
    require(tie['ms_left'] == 0 and tie['latest_read'] == 'ambiguous' and tie['integer_gate'])
    require(not tie['observed_fresh_rows'])
    return dict(expired_before_next=result[0]['next_read'], survived_next=result[1]['next_read'],
                multi_pair_limited=multi['next_read'], gap=gap[0]['next_read'],
                stale_by_one_float_but_ms_equal=tie['integer_gate'])
