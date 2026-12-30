"""PIP-117. Pure aggregate function over decoded public records. No I/O."""
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import math

START = int(datetime(2026,12,28,1,21,16,tzinfo=UTC).timestamp())
END = int(datetime(2026,12,28,12,18,tzinfo=UTC).timestamp())
LOOKBACK = START - 3630
MARKET = 'strength-pool-v1'
VETO = ('RUG_GUARD', 'MACRO_CHIEF')
REQUIRED = frozenset((*VETO, 'DEV_WATCHER', 'MIGRATION', 'POSITION_SIZER',
                      'LIQUIDITY_WARDEN', 'SNIPER_EXEC', 'EXIT_MANAGER'))
ROLES = REQUIRED.union(('TG_SCANNER', 'X_SENTIMENT', 'WHALE_TRACKER', 'VOLUME_ANALYST'))
NOTICES = {
    'Buy skipped. The trial swap would move unexpected SOL.': 'sol',
    'Entry quote was older than the price used for the vote.': 'old',
}
ISSUER = 'Issuer warning on this token. Entry blocked.'


def require(condition, field):
    if not condition:
        raise ValueError(field)


def integer(x):
    return type(x) is int and x > 0


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def hash_of(obj):
    text = json.dumps(obj, allow_nan=False, sort_keys=True, ensure_ascii=True, separators=(',', ':'))
    return sha256(text.encode('utf-8')).hexdigest()


def evidence(d):
    require(d['source'] == d['mode'] == 'live' and d['reference_only'] is False, 'source')
    require(integer(d['cycle']) and d['faults'] == [], 'cycle or faults')
    require(d['roster'] == MARKET or (d['at'] < START and d['roster'] == 'flip12-v1'), 'roster')
    e = d['evidence']
    require(type(e) is dict and d['evidence_hash'] == hash_of(e), 'evidence digest')
    require(e['source'] == 'live' and number(d['price']) and d['price'] > 0, 'evidence price')
    require(all(e[k] == d[k] and type(e[k]) is type(d[k]) for k in ('symbol','mint','price')), 'evidence binding')
    market = tuple(e[k] for k in ('mint','pair','quote_mint','dex_id','token_program'))
    require(all(type(k) is str and 1 <= len(k) <= 128 for k in market), 'market definition')
    votes = d['votes']
    require(type(votes) is list and len(votes) == len(ROLES), 'vote count')
    by_role = {}
    for v in votes:
        require(type(v) is dict and set(v) == {'agent','vote','reason','confidence'}, 'vote fields')
        require(v['agent'] in ROLES and v['agent'] not in by_role, 'vote role')
        require(v['vote'] in ('YES','NO') and type(v['confidence']) is int
                and 0 <= v['confidence'] <= 100, 'vote value')
        require(type(v['reason']) is str and 0 < len(v['reason']) <= 512 and v['reason'].strip(), 'vote reason')
        by_role[v['agent']] = v
    yes = {role for role,v in by_role.items() if v['vote'] == 'YES'}
    require(type(d['yes']) is int and d['yes'] == len(yes), 'vote tally')
    require(d['vetoes'] == [role for role in VETO if role not in yes], 'veto tally')
    require(type(d['approved']) is bool and d['event'] == ('approval' if d['approved'] else 'skip'), 'approval flag')
    if d['approved']:
        require(len(yes) >= 10 and not d['vetoes'] and (d['roster'] != MARKET or REQUIRED <= yes), 'required votes')
    if d['roster'] == MARKET:
        require(number(d['market_at']) and 0 < d['market_at'] <= d['at'], 'market time')
        h = d['market_hash']
        require(type(h) is str and len(h) == 64 and set(h) <= set('0123456789abcdef'), 'history field')
    point = dict(pool=market, cycle=d['cycle'], at=d['at'], observed_at=e['observed_at'], price=e['price'],
                 depth=e['liquidity_usd'], audit_at=e['audit_at'], top=e['top10_pct'],
                 largest=e['largest_pct'], mint_disabled=e['mint_disabled'],
                 freeze_disabled=e['freeze_disabled'], safe=e['contract_safe'])
    return market, point, by_role['DEV_WATCHER']['reason'] == ISSUER


def check_history(d, point, flagged, journal):
    now = d['market_at']
    earlier = [p for p in journal if 0 <= now - p['at'] <= 3600]
    current = dict(point, at=now)
    for prior, following in zip(earlier, earlier[1:] + [current]):
        require(prior['at'] < following['at'] and prior['cycle'] < following['cycle'], 'history order')
    history = dict(current=current, previous=earlier, flagged=flagged, verified=True)
    require(d['market_hash'] == hash_of(dict(version=MARKET, history=history)), 'history digest')


def reverse_below(d):
    e, plan = d['evidence'], d['plan']
    require(e['quote_full'] is True and e['quote_status'] == 'verified', 'quote verification')
    require(e['dex_id'] == 'pumpswap' and e['pair'] == e['quote_pool']
            and e['mint'] == e['quote_mint_in_scope'], 'quote binding')
    def decimal(value):
        require(number(value), 'quote number')
        return Decimal(str(value))
    t0, t1, t2 = map(decimal, (e['quote_at'], e['exit_quote_at'], d['at']))
    require(1 <= t0 <= t1 <= t2 and t1 - t0 <= 12 and t2 - t0 <= 60, 'quote age')
    for key in ('entry_quote_raw','return_quote_raw','tokens_quote_raw'):
        require(integer(e[key]) and e[key] < 2**64, 'quote units')
    require(decimal(plan['amount']) * 1_000_000 == e['entry_quote_raw'], 'quote principal')
    require(0 <= decimal(plan['gas_usd']) <= Decimal('.1') and 0 <= decimal(e['impact_pct']) <= 1, 'quote limits')
    rate = e['quote_usdc_price']
    require(rate is None or Decimal('.995') <= decimal(rate) <= Decimal('1.005'), 'quote conversion')
    decimals = e.get('mint_decimals')
    require(decimals is None or type(decimals) is int and 0 <= decimals <= 255, 'quote decimals')
    return e['return_quote_raw'] < e['entry_quote_raw']


def classify(d, lookup, used):
    ballot = hash_of([d['roster'], d['evidence_hash'], d['market_hash'], d['votes']])
    ref = (d['cycle'], ballot)
    require(ref not in used, 'duplicate approval')
    used.add(ref)
    found = lookup.get(ref, ())
    require(len(found) == 1, 'missing or ambiguous refusal')
    msg = found[0]
    require(msg['pending'] is False and msg['armed'] is False, 'refusal state')
    require(number(msg['at']) and 0 <= Fraction(msg['at']) - Fraction(d['at']) <= 60, 'refusal timing')
    require(type(msg['message']) is str and msg['message'] in NOTICES, 'refusal text')
    return NOTICES[msg['message']]


def _count(decisions, messages):
    lookup = defaultdict(list)
    for msg in messages:
        require(type(msg) is dict, 'notice row')
        if 'blocked_ballot' not in msg:
            continue
        cycle, digest = msg.get('blocked_cycle'), msg['blocked_ballot']
        if integer(cycle) and type(digest) is str and len(digest) == 64:
            lookup[cycle,digest].append(msg)
    rows = []
    for d in decisions:
        require(type(d) is dict and number(d.get('at')), 'decision time')
        if not LOOKBACK <= d['at'] < END:
            continue
        if d.get('reference_only') is True:
            if d['at'] >= START:
                require(d.get('source') == 'live' and d.get('event') not in ('approval','error','breaker')
                        and d.get('approved') is not True, 'invalid reference')
            continue
        if d['at'] < START and (d.get('source') != 'live' or d.get('event') in ('error','breaker')):
            continue
        rows.append(d)
    seen, used, markets, passed = set(), set(), set(), set()
    histories = defaultdict(list)
    result = dict(reviews=0, unique_pools=0, approvals=0, approval_pools=0,
                  old=0, sol=0, first_old=0, first_sol=0, reverse_below=0)
    for d in sorted(rows, key=lambda record:(record['at'],record['cycle'])):
        market, point, flagged = evidence(d)
        token_cycle = (market[0], d['cycle'])
        require(token_cycle not in seen, 'duplicate decision')
        seen.add(token_cycle)
        prior = histories[market]
        if d['at'] >= START:
            check_history(d, point, flagged, prior)
            markets.add(market)
            result['reviews'] += 1
            if d['approved']:
                category = classify(d, lookup, used)
                result['reverse_below'] += int(reverse_below(d))
                result['approvals'] += 1
                result[category] += 1
                if market not in passed:
                    passed.add(market)
                    result['first_' + category] += 1
        prior.append(point)
    result['unique_pools'] = len(markets)
    result['approval_pools'] = len(passed)
    require(result['approvals'] == result['old'] + result['sol'] == len(used), 'notice sums')
    require(result['first_sol'] + result['first_old'] == len(passed), 'first market sums')
    return result


def counts(decisions, messages):
    """Consume public decoded mappings. Return integer aggregates only. No writes or imports from the app."""
    try:
        return _count(decisions, messages)
    except (KeyError, TypeError, ArithmeticError, RecursionError, AttributeError):
        raise ValueError('invalid public fields') from None
