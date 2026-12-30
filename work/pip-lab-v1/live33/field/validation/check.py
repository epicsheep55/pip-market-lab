"""Check sanitized receipts without loading any application or gate."""
from math import floor, ceil

SKIPS = {'safety', 'recency', 'account', 'chart', 'deferral', 'setup', 'no_reader'}


def require(ok, note):
    if not ok:
        raise ValueError(note)


def count(x, maximum=3):
    return type(x) is int and 0 <= x <= maximum


def clock(x):
    return type(x) in (int, float) and 0 < x < 10**11


def check(row, cycle):
    c, labels, tally = row['counts'], row['label_totals'], row['row_counts']
    require(type(row['cycle']) is int and row['cycle'] == cycle, 'cycle')
    n, req, done = (c[k] for k in ('candidates', 'requested', 'complete'))
    skip, fail = row['skipped'], row['failed']
    matched, missed, fresh = (tally.get(k, 0) for k in ('matched', 'unmatched', 'fresh_rows'))
    require(all(count(v) for v in (n, req, done, skip, fail, matched, missed, fresh)), 'counts')
    require(n == req + skip == matched + missed and req == done + fail, 'balance')
    require(fresh <= min(done, matched), 'matched_fresh')
    sizes = [tally.get(k, 0) for k in ('pair_50', 'pair_82')]
    require(all(count(x) for x in sizes) and sum(sizes) <= min(done, matched), 'matched_sizes')
    require(all(count(v) and v for v in labels.values()) and sum(labels.values()) == n, 'labels')
    require(labels.get('complete', 0) == done, 'completion_label')
    known = sum(labels.get(k, 0) for k in SKIPS)
    require(known <= skip <= known + labels.get('unknown', 0), 'skip_label')
    state = row['state']
    require(state in ('recent', 'expired', 'failed', 'safety_skipped', 'skipped',
                      'no_candidates', 'pending', 'invalid', 'stale'), 'state')
    require(type(row['price_marks']) is bool and type(row['projected']) is bool
            and row['quote_health'] is (state == 'recent'), 'flags')
    require(count(c['holds'], 6) and c['holds'] >= int(not row['projected']) + int(bool(missed)),
            'hold_count')
    at, now, end = row['at'], c['now_ms'], c['fresh_until_ms']
    require(clock(at) and count(now, 10**14) and now >= ceil(at*1000), 'chronology')
    require(count(end, 10**14) and bool(end) == bool(done), 'deadline')
    require(end <= floor((at+60)*1000), 'upper_bound')
    holds = [name for name, flag in (
        ('projection', not row['projected']), ('unmatched', missed), ('collector', c['holds']),
        ('unclassified_skip', known != skip), ('age_not_bracketed', now - floor(at*1000) >= 135000),
        ('health_unconfirmed', state in ('pending', 'invalid', 'stale'))) if flag]
    if not done:
        timing = 'no_pair'
        expected = ('no_candidates' if not n else 'failed' if req
                    else 'safety_skipped' if labels.get('safety') == n else 'skipped')
        if 'health_unconfirmed' not in holds:
            require(state == expected, 'no_pair_state')
    else:
        confirmed = 'health_unconfirmed' not in holds
        require(not confirmed or state in ('recent', 'expired'), 'pair_state')
        if end > now:
            timing = 'fresh_through_observation'
            require(not confirmed or state == 'recent', 'early_expiry')
            require(missed or fresh, 'missing_fresh_match')
        elif end >= now-1:
            timing = 'boundary'
            holds.append('millisecond_boundary')
        elif end+2 <= floor(at*1000):
            timing = 'expired_before_publication'
            require(not confirmed or state == 'expired', 'false_fresh')
            require(not fresh, 'expired_match')
        else:
            timing = 'expired_by_observation'
            require(not fresh, 'expired_match')
            holds.append('health_time_unknown')
        if state == 'expired' and fresh:
            holds.append('matched_clock_disagreement')
    return dict(cycle=cycle, published=at, observed_upper_ms=now, state=state, candidates=n,
                skipped=skip, requested=req, failed=fail, completed=done, matched=matched,
                fresh_matched=fresh, projected=row['projected'], price_marks=row['price_marks'],
                quote_health=row['quote_health'], timing=timing,
                deadline_minus_observation_ms=end-now if done else None, holds=holds)


def first_pair(first, row):
    result = check(row, first['cycle'])
    require(first['published'] == result['published'] and clock(first['at'])
            and first['published'] <= first['at'], 'publication')
    a, b = first['counts'], row['counts']
    require(a.keys() == b.keys() and all(type(a[k]) is type(b[k]) and a[k] == b[k]
            for k in a if k != 'now_ms'), 'first_counts')
    require(ceil(first['at']*1000) == a['now_ms'] <= b['now_ms'], 'first_clock')
    require(all(first[k] == row[k] for k in ('skipped', 'failed')), 'first_dispositions')
    return dict(cycle=first['cycle'], published=first['published'],
                first_observation=first['at'], later_observation_upper_ms=b['now_ms'],
                observation_delta_ms=b['now_ms']-a['now_ms'], state=result['state'],
                timing=result['timing'], projected=result['projected'])


def served(row, http):
    """Only observations saved by the operator. Bound the integer health time using the poll."""
    m, c = http['monitor'], row['counts']
    require(type(m) is dict and set(m) == {'cycle','at','skipped','requested','failed',
                                            'complete','fresh_until'}, 'served_keys')
    for obj in (m, http):
        for key in ('cycle','at'):
            require(type(obj[key]) is type(row[key]) and obj[key] == row[key], 'served_publication')
    require(count(http['candidates']) and http['candidates'] == c['candidates'], 'served_count')
    for key in ('skipped','failed','requested','complete'):
        require(count(m[key]) and m[key] == (row if key in row else c)[key], 'served_monitor')
    before, after, k = (http[name] for name in ('before','after','checked_at'))
    require(clock(before) and clock(after) and before <= after and after >= row['at']
            and count(k, 10**11), 'served_clock')
    lo, hi = max(before, k, row['at']), min(after, k+1)
    require(lo <= hi and lo < k+1, 'served_window')
    end = m['fresh_until']
    require(type(end) in (int,float) and 0 <= end <= m['at']+60
            and floor(end*1000) == c['fresh_until_ms'] and bool(end) == bool(m['complete']),
            'served_deadline')
    require(http['state'] in ('recent','expired','pending','invalid','stale','skipped','safety_skipped',
                               'failed','no_candidates') and http['recent'] is (http['state'] == 'recent'),
            'served_freshness')
    issues = []
    if not (http['watch_only'] is True and http['script_verified'] is True
            and type(http['workers']) is int and http['workers'] == 12):
        issues.append('served_context')
    if hi-row['at'] >= 135:
        issues.append('served_age')
    elif not end:
        require(http['state'] == row['state'], 'served_no_pair')
    elif end < lo:
        require(http['state'] == 'expired', 'served_expired')
    elif end >= hi:
        require(http['state'] == 'recent', 'served_recent')
    else:
        require(http['state'] in ('recent','expired'), 'served_state')
        issues.append('served_boundary')
    return dict(cycle=row['cycle'], checked_at=k, lower=lo, upper=hi, upper_inclusive=hi < k+1,
                state=http['state'], fresh_until=end, holds=issues)
