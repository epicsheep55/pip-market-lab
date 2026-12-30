"""Independent integer-cent oracle for the frozen fictional rights desk."""
from copy import deepcopy
from fractions import Fraction
from math import floor


# Manually resolved allocation schedules, all in cents per purchased right.
# The vectors do not come from the implementation under review.
_SALES = (2400000, 2000000, 1600000, 1200000)
_STOP = _SALES[:3] + (0,)
_LOWER = (1920000, 1600000, 1280000, 960000)
_LICENSE = (60000, 50000, 40000, 30000)
_TOP = (54000, 45000, 36000, 0)
_ZERO = (0, 0, 0, 0)
_FROZEN = {
    # business cash, gross allocations, actual remittance months, allocated write-offs
    'first':        (_SALES, _TOP, (4, 7, 10, None), _ZERO),
    'junior':       (_SALES, (54000, 45000, 0, 0), (4, 7, None, None), _ZERO),
    'lower_sales':  (_LOWER, (43200, 36000, 28800, 0), (4, 7, 10, None), _ZERO),
    'lag':          (_SALES, _TOP, (7, 10, 13, None), _ZERO),
    'default_25':   (_STOP, _TOP, (4, 7, 15, None), (0, 0, 27000, 0)),
    'default_zero': (_STOP, _TOP, (4, 7, None, None), (0, 0, 36000, 0)),
    'royalty':      (_LICENSE, (10800, 36000, 28800, 21600), (4, 7, 10, 13), _ZERO),
    'royalty_loss': ((60000, 50000, 20000, 15000), (10800, 36000, 14400, 10800),
                     (4, 7, 10, 13), _ZERO),
    'equity_none':  (_SALES, _ZERO, (None, None, None, None), _ZERO),
    'equity_half':  (_SALES, (8250, 3750, 0, 0), (4, 7, None, None), _ZERO),
}
_BOOKS = {'tiny': (800, 0), 'single': (4000000, 1), 'scaled': (4000000, 39)}
_PRINCIPAL, _ENTRY, _DRAW = 100000, 1000, 400000
_ALL_IN = _PRINCIPAL + _ENTRY


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _claims():
    out = {}
    for label, schedules in _FROZEN.items():
        rows = out[label] = []
        for n, (base, amount, month, impairment) in enumerate(zip(*schedules, strict=True), 1):
            cash = amount - impairment
            # floor(98% paid) = paid - ceil(2% paid), including non-cent percentages.
            net = floor(Fraction(49 * cash, 50))
            _need((cash == 0) == (month is None), 'oracle_payment')
            extras = _breakdown(label, n, base, amount, sum(r['allocated'] for r in rows))
            rows.append(dict(quarter=n, gross=base, allocated=amount, collected=cash,
                             written_off=impairment, receipt_month=month, net=net, fee=cash-net,
                             **extras))
    return out


def _breakdown(label, n, base, amount, cumulative):
    if label.startswith('royalty'):
        recoupment = 45000 if n == 1 else 0
        admin = (base-recoupment)//10
        _need(amount*5 == 4*(base-recoupment-admin), 'royalty_schedule')
        return dict(recoupment=recoupment, unrecouped=0, administration=admin,
                    other_holders=amount//4)
    eligible = base*9//10
    post_reserve = max(0, eligible-1000000)
    terms = dict(refunds=base-eligible, reserve=eligible-post_reserve)
    if label.startswith('equity'):
        available = max(0, post_reserve-500000)
        distributed = amount*40
        _need(distributed == (available//2 if label=='equity_half' else 0), 'equity_schedule')
        return dict(**terms, lender=post_reserve-available, available=available,
                    distributed=distributed, other_holders=distributed-amount,
                    retained=available-distributed)
    limited = min(135000-cumulative, eligible//40)
    lender = min(500000, post_reserve - (0 if label=='junior' else amount))
    priority_cash = post_reserve - (lender if label=='junior' else 0)
    _need(amount==min(limited,priority_cash), 'rank_schedule')
    return dict(**terms, eligible=eligible, claim=eligible//40, cap_limited_claim=limited,
                lender=lender, residual=post_reserve-lender-amount)


def _book(rows, mode):
    start, lots = _BOOKS[mode]
    cost = lots * _ALL_IN
    def settled(field, through):
        return lots * sum(r[field] for r in rows if r['receipt_month'] is not None
                          and r['receipt_month'] <= through)
    # Arrival dates bound cumulative payable withdrawals. Each month can add at
    # most one new payment. Missed months never create an entitlement to catch up.
    paid = []
    for month in range(1,13):
        above_floor = settled('net', month) - cost
        cumulative_limit = max(above_floor // _DRAW, 0)
        if cumulative_limit > len(paid):
            paid.append(month)
    drawn = len(paid) * _DRAW
    def balance(month):
        received = settled('net', month)
        gross = settled('collected', month)
        surplus = received - cost
        unresolved = max(0, -surplus)
        restored = cost - unresolved
        entry_back = max(0, restored - lots * _PRINCIPAL)
        return dict(received=received, gross=gross, fees=gross-received,
                    surplus=surplus, pending=settled('net',16)-received,
                    cash=start+surplus-drawn, principal_back=restored-entry_back,
                    entry_back=entry_back, unrecovered=unresolved)
    year, end = balance(12), balance(16)
    return dict(start=start, lots=lots, cost=cost, missed=12-len(paid), withdrawals=drawn,
                paid_months=paid, by12=year, by16=end, affordable12=year['cash']//_ALL_IN, renewed=0)


def _expected():
    claims = _claims()
    portfolios = {key:{mode:_book(rows,mode) for mode in _BOOKS} for key,rows in claims.items()}
    return claims, portfolios


def _same(actual, reference, path):
    # Strict equality also excludes booleans substituted for integer values.
    _need(type(actual) is type(reference), path)
    if type(reference) is dict:
        _need(actual.keys() == reference.keys(), path)
        for key, value in reference.items():
            _same(actual[key], value, path+'.'+key)
    elif type(reference) is list:
        _need(len(actual)==len(reference), path)
        for pos, (a,b) in enumerate(zip(actual,reference,strict=True)):
            _same(a,b,path+'.'+str(pos))
    else:
        _need(actual == reference, path)


def _audit(cases, portfolios, expected):
    _same(cases, expected[0], 'cases')
    _same(portfolios, expected[1], 'portfolios')
    for label, books in portfolios.items():
        for mode, book in books.items():
            for horizon in ('by12','by16'):
                snap = book[horizon]
                _need(snap['cash'] + book['withdrawals'] + book['cost'] + snap['fees']
                      == book['start'] + snap['gross'], 'cash_conservation')
                _need(snap['principal_back'] + snap['entry_back'] + snap['unrecovered']
                      == book['cost'], 'capital_recovery')
                _need(snap['pending'] + snap['received'] == book['by16']['received'],
                      'paid_vs_pending')
            for month in range(1,13):
                receipts = sum(r['net'] for r in cases[label] if r['receipt_month'] and
                               r['receipt_month']<=month) * book['lots']
                opening = book['start'] - book['cost'] + receipts
                opening -= _DRAW * sum(t < month for t in book['paid_months'])
                _need((month in book['paid_months']) == (opening >= book['start']+_DRAW),
                      'monthly_preservation')
    return True


def _negatives(reference):
    edits = [
        ('cases.first.2.lender', 440000),
        ('cases.first.3.cap_limited_claim', 27000),
        ('cases.junior.2.lender', 404000),
        ('cases.lower_sales.3.reserve', 1000000),
        ('cases.royalty.1.recoupment', 45000),
        ('cases.royalty.0.administration', 6000),
        ('cases.equity_half.1.other_holders', 150000),
        ('cases.equity_none.0.retained', 0),
        # Wrong priority, premature and unpaid claims, cap overshoot and fee placement.
        ('cases.first.3.allocated', 27000),
        ('cases.junior.2.allocated', 36000),
        ('cases.lower_sales.3.allocated', 21600),
        ('cases.first.0.allocated', 60000),
        ('cases.first.0.collected', 52920),
        ('cases.first.0.receipt_month', None),
        ('cases.first.3.receipt_month', 13),
        ('cases.lag.2.receipt_month', 12),
        ('cases.default_25.2.receipt_month', 10),
        ('cases.default_25.2.written_off', 0),
        ('cases.default_25.2.fee', 720),
        ('cases.default_25.3.gross', 1200000),
        ('cases.default_zero.2.collected', 36000),
        ('cases.default_zero.2.receipt_month', 15),
        ('cases.default_zero.2.fee', 720),
        ('cases.royalty.0.allocated', 43200),
        ('cases.royalty.1.allocated', 3600),
        ('cases.royalty_loss.2.allocated', 28800),
        ('cases.equity_none.0.collected', 54000),
        ('cases.equity_half.0.allocated', 16500),
        ('cases.equity_half.2.allocated', 5500),
        # Capital counted as surplus, unearned renewal and reuse of already drawn cash.
        ('portfolios.first.tiny.lots', 1),
        ('portfolios.first.tiny.renewed', False),
        ('portfolios.first.single.lots', 39),
        ('portfolios.first.single.cost', 100000),
        ('portfolios.first.single.by12.surplus', 132300),
        ('portfolios.first.scaled.lots', 40),
        ('portfolios.first.scaled.paid_months', [9,11,12]),
        ('portfolios.first.scaled.paid_months', [10,10,12]),
        ('portfolios.first.scaled.withdrawals', 4800000),
        ('portfolios.first.scaled.missed', 0),
        ('portfolios.first.scaled.by12.cash', 5220700),
        ('portfolios.first.scaled.affordable12', 51),
        ('portfolios.first.scaled.renewed', 39),
        ('portfolios.junior.single.by12.entry_back', 1000),
        ('portfolios.junior.single.by12.principal_back', 100000),
        ('portfolios.lag.scaled.paid_months', [13,14,15]),
        ('portfolios.lag.scaled.by12.pending', 0),
        ('portfolios.lag.scaled.by12.cash', 5220700),
        ('portfolios.lag.scaled.affordable12', 51),
        ('portfolios.default_25.single.by12.unrecovered', 0),
        ('portfolios.default_zero.single.by16.pending', 35280),
        ('portfolios.royalty.single.by16.gross', 180000),
        ('portfolios.equity_none.scaled.by16.cash', 4000000),
    ]
    for path, wrong in edits:
        cases, portfolios = deepcopy(reference)
        target = dict(cases=cases,portfolios=portfolios)
        parts = path.split('.')
        for key in parts[:-1]:
            target = target[int(key) if key.isdecimal() else key]
        target[parts[-1]] = wrong
        try:
            _audit(cases,portfolios,reference)
        except ValueError as exc:
            _need(str(exc)==path or str(exc).startswith(path+'.'), 'mutation_reason')
        else:
            raise AssertionError('missed '+path)
    return len(edits)


def check(cases, portfolios):
    """Compare all fields for the ten stress paths and three alternative accounts."""
    reference = _expected()
    _audit(cases,portfolios,reference)
    scaled = {label:book['scaled'] for label,book in portfolios.items()}
    _need(scaled['first']['paid_months']==[10,11,12] and scaled['lag']['paid_months']==[]
          and scaled['first']['by16']['received']==scaled['lag']['by16']['received'],
          'delay_control')
    losses = {when:sum(book[when]['surplus'] < 0 for book in scaled.values())
              for when in ('by12','by16')}
    return dict(cases=len(cases), quarters=sum(map(len,cases.values())),
                alternative_accounts=sum(map(len,portfolios.values())),
                snapshots=2*sum(map(len,portfolios.values())),
                scheduled_months=12*sum(map(len,portfolios.values())),
                unrecovered_scaled_cases=losses, most_draws=max(len(b['paid_months']) for b in scaled.values()),
                annual_target_cases=sum(b['by12']['surplus']>=12*_DRAW for b in scaled.values()),
                all_twelve_draws=sum(b['missed']==0 for b in scaled.values()),
                renewed_lots=sum(b['renewed'] for b in scaled.values()),
                rejected_mutations=_negatives(reference), verified_monthly_income=None)


def _extended_reference():
    claims, portfolios = _expected()
    monthly, per_lot = {}, {}
    for label, rows in claims.items():
        scaled = portfolios[label]['scaled']
        payments = {r['receipt_month']:r for r in rows if r['collected']}
        _need(len(payments)==sum(bool(r['collected']) for r in rows),'schedule_collision')
        def available(m):
            paid = sum(r['net'] for t,r in payments.items() if t<=m)
            draws = sum(t<=m for t in scaled['paid_months'])
            return 61000 + paid*39 - draws*_DRAW
        timeline = monthly[label] = []
        for month in range(1,17):
            p = payments.get(month, {})
            timeline.append(dict(month=month, opening=available(month-1),
                gross=p.get('collected',0)*39, fees=p.get('fee',0)*39,
                received=p.get('net',0)*39, withdrawal=_DRAW if month in scaled['paid_months'] else 0,
                scheduled=_DRAW if month<=12 else 0, closing=available(month)))
        recover = [m for m in payments if sum(r['net'] for t,r in payments.items() if t<=m)>=_ALL_IN]
        per_lot[label] = dict(allocated=sum(r['allocated'] for r in rows),
            write_off=sum(r['written_off'] for r in rows), break_even_month=min(recover,default=None),
            last_receipt=max(payments,default=None), eligibility_verified=False, costs_verified=False,
            repeat_inventory_verified=False, observed_cashflows=0, verified_new_lots=0)
    return dict(scaled_months=monthly, per_lot=per_lot, unit='USD cents',
                assumed_all_in_cost=_ALL_IN, annual_surplus_test=4800000,
                held_cash_if_unverified={'tiny':800,'large':4000000}, real_purchases=0,
                real_distributions=0, confirmed_monthly_surplus=None)


def check_result(result):
    """Also test retained monthly paths and the evidence limits on the whole report."""
    summary = check(result['scenarios'],result['portfolios'])
    expected = _extended_reference()
    values = {key:result[key] for key in expected}
    _same(values,expected,'report')
    tests = [
        (('scaled_months','first',8,'withdrawal'),400000),
        (('scaled_months','first',9,'closing'),5220700),
        (('scaled_months','lag',12,'withdrawal'),400000),
        (('scaled_months','default_25',14,'received'),0),
        (('per_lot','first','verified_new_lots'),39),
        (('per_lot','junior','break_even_month'),7),
        (('per_lot','royalty','costs_verified'),True),
        (('per_lot','equity_none','last_receipt'),13),
        (('confirmed_monthly_surplus',),0),
        (('real_distributions',),1),
    ]
    for path, value in tests:
        variant = deepcopy(values)
        target = variant
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = value
        try:
            _same(variant,expected,'report')
        except ValueError as exc:
            _need(str(exc)=='report.'+'.'.join(map(str,path)), 'extended_reason')
        else:
            raise AssertionError('changed_report')
    return dict(summary, checked_scaled_months=sum(map(len,values['scaled_months'].values())),
                additional_rejections=len(tests))


