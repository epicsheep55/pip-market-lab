"""Independent receipt consistency checks. No replay, import or quote acquisition."""
import re
from fractions import Fraction


def _require(test, label):
    if not test:
        raise ValueError(label)


def _number(s, cents=False):
    pattern = r'-?[0-9]+\.[0-9]{2}' if cents else r'-?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,2})?'
    _require(type(s) is str and len(s) <= 80 and re.fullmatch(pattern, s), 'decimal')
    return Fraction(s)


def _int(x):
    _require(type(x) is int and x >= 0, 'integer')
    return x


def _index(rows):
    _require(type(rows) is list and len(rows) == 3, 'three sleeves')
    by_market = {row['market']: row for row in rows}
    symbols = {re.sub('[-/]', '', key.upper()) for key in by_market}
    _require(symbols == {'BTCUSD', 'ETHUSD', 'SOLUSD'}, 'market identity')
    return by_market


def _quote(q):
    for key in ('entry_issue', 'exit_issue', 'pair_issue'):
        v = q[key]
        _require(v is None or (type(v) is str and v.strip()), 'ambiguous issue')
    for issue, prefix, side in (('entry_issue', 'first', 'earlier_ask'),
                                ('exit_issue', 'second', 'later_bid')):
        if q[issue] is None:
            _require(_number(q[side]) > 0 and _number(q[side+'_size']) > 0, 'one-sided evidence')
            _require(_int(q[prefix+'_source_us']) > 0 and
                     _int(q[prefix+'_age_ns']) <= 15_000_000_000, 'quote age')
        else:
            _require(q['pair_issue'] is not None and q[prefix+'_source_us'] is None, 'bad source')
    if q['pair_issue'] is not None:
        _require(q['source_gap_us'] is q['receipt_gap_ns'] is None, 'unmatched interval')
        return
    dt = _int(q['source_gap_us'])
    elapsed = _int(q['receipt_gap_ns'])
    _require(30_000_000 <= dt <= 3_600_000_000 and
             30_000_000_000 <= elapsed <= 3_600_000_000_000, 'visit interval')
    _require(q['second_source_us'] - q['first_source_us'] == dt, 'source order')
    _require(abs(elapsed - dt * 1000 - q['second_age_ns'] + q['first_age_ns']) < 1000,
             'receipt clock')


def _leg(p, q, cap):
    state = p['status']
    _require(state in ('closed', 'open', 'no_entry'), 'unknown position')
    _require(p['evidence_issue'] == q['pair_issue'], 'pair issue mismatch')
    if state != 'closed':
        _require(p['exit_proceeds'] is p['pnl'] is None, 'invented sale')
    if state == 'no_entry':
        _require(p['entry_cost'] is p['displayed_bid_coverage'] is None and
                 all(p[k] is None or _number(p[k]) == 0 for k in ('quantity','residual')),
                 'rejected position')
        return 0, 0
    qty, debit = _number(p['quantity']), _number(p['entry_cost'])
    _require(q['entry_issue'] is None and 0 < qty <= _number(q['earlier_ask_size'])
             and qty * _number(q['earlier_ask']) <= debit <= cap
             and (100*debit).denominator == 1, 'entry unsupported')
    covered = None if q['pair_issue'] is not None else _number(q['later_bid_size']) >= qty
    _require(p['displayed_bid_coverage'] is covered, 'coverage mismatch')
    if state == 'open':
        _require(_number(p['residual']) == qty, 'missing open lot')
        return debit, 0
    _require(covered is True and _number(p['residual']) == 0, 'uncovered close')
    credit = _number(p['exit_proceeds'])
    _require(0 <= credit <= qty * _number(q['later_bid']) and
             (100*credit).denominator == 1 and _number(p['pnl']) == credit-debit, 'sale mismatch')
    return debit, credit


def _review(r):
    _require(r['research_only'] is True and r['live_authority'] is False and
             _int(r['orders']) == 0 and r['venue'] == 'Bitstamp' and r['currency'] == 'USD',
             'paper USD only')
    quotes = _index(r['observations'])
    for q in quotes.values():
        _quote(q)
    for label, issue in (('first_usable','entry_issue'), ('later_usable','exit_issue'),
                         ('matched_markets','pair_issue')):
        _require(_int(r[label]) == sum(q[issue] is None for q in quotes.values()), label)
    expected = {(a,b) for a in (8,40000) for b in (60,120)}
    output = []
    _require(type(r['cases']) is list, 'cases')
    for c in r['cases']:
        start, rate = _number(c['capital_usd'], True), _int(c['fee_bps_each_side'])
        _require((start,rate) in expected, 'case key')
        expected.remove((start,rate))
        _require(c['role'] == ('base' if rate == 60 else 'cost_stress'), 'scenario role')
        positions = _index(c['positions'])
        _require(positions.keys() == quotes.keys(), 'observation join')
        flows = {m:_leg(p, quotes[m], Fraction((100*start)//3,100)) for m,p in positions.items()}
        states = [p['status'] for p in positions.values()]
        held, sold = states.count('open'), states.count('closed')
        for key, n in (('paper_entries',held+sold), ('paper_sales',sold),
                       ('no_entries',3-held-sold), ('unpriced_positions',held)):
            _require(_int(c[key]) == n, key)
        debit, credit = (sum(f[i] for f in flows.values()) for i in (0,1))
        realized = sum(b-a for m,(a,b) in flows.items() if positions[m]['status'] == 'closed')
        cash = start - debit + credit
        for key, value in dict(cash_control_usd=start, entry_debit_usd=debit,
                               cash_before_sales_usd=start-debit, exit_credit_usd=credit,
                               remaining_cash_usd=cash, closed_only_pnl_usd=realized if sold else None,
                               portfolio_pnl_usd=None if held else cash-start,
                               ending_value_usd=None if held else cash).items():
            _require(c[key] is None if value is None else _number(c[key], True) == value, key)
        output.append({k:c[k] for k in ('capital_usd','fee_bps_each_side','paper_sales','no_entries',
                                        'unpriced_positions','remaining_cash_usd','ending_value_usd')})
    _require(not expected, 'missing alternative')
    return output


def proof(report):
    base = dict(name='spot', unit='USD', spendable=None, additive=False)
    if report is None:
        return dict(base, status='unreviewed', rows=None, reported=None, withheld=None)
    try:
        alternatives = _review(report)
    except (KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        raise ValueError('invalid receipt') from exc
    withheld = sum(c['ending_value_usd'] is None for c in alternatives)
    return dict(base, status='reviewed', rows=4, reported=4-withheld, withheld=withheld,
                alternatives=alternatives, orders=0, matched_markets=report['matched_markets'],
                limitation='Four paper alternatives share observations. Missing exits retain the debit and withhold account value. Cash-only cases can report an end value with zero sales. Displayed coverage cannot establish a fill.')
