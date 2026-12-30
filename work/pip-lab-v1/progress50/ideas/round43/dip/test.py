"""Invented UTC offsets from D=0. Entry modeled once. No historical inputs."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
import json
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
FEE, EXTRA, TICK = D('.001'), D('.0002'), D('.0001')


def rounded(ref, buy):
    adj = ref * (1+FEE if buy else 1-FEE)
    return (adj/TICK).to_integral_value(rounding=ROUND_CEILING if buy else ROUND_FLOOR)*TICK


def fit(cash, ref):
    # Artificial whole-unit lots. Base limits 1 to 100, gross limits $0.10 to $10.
    p = rounded(ref, True)
    cap = min(D('.62'), cash/10)
    units = (cap-EXTRA)//(p*(1+FEE))
    if not (1 <= units <= 100 and D('.42') <= units*p <= 10):
        return None
    if rounded(p*D('.85'), False)*units < D('.10'):
        return None
    return units, p, units*p*(1+FEE)+EXTRA


def invented():
    a = {(t, 'pick'):'A' for t in range(0, 55, 6)}
    a[-1,'close'] = D('.4990')
    for t in range(1, 50):
        a[t,'open'] = D('.4990')
        a[t,'low'] = D('.48')
        a[t,'close'] = D('.51')
    return a


def run(series, end=55, cash=D('8')):
    detail = dict(debit=None, credit=None, assessment=None, actual_renewal=False, checks=[])

    def get(t, field):
        x = series[t,field]
        if field != 'pick' and (not x.is_finite() or x <= 0):
            raise ValueError('missing valid price')
        return x

    def sell(ref, t, why):
        gross = units*rounded(ref, False)
        if not D('.10') <= gross <= 10:
            raise ValueError('unresolved original sale')
        return dict(detail, status=why, sale=t, credit=gross*(1-FEE)-EXTRA,
                    next_review=(t//6+1)*6)

    try:
        if 25 >= end:
            return dict(detail,status='late')
        sym = get(0,'pick')
        assert sym and fit(cash, get(-1,'close'))
        units, buy, debit = fit(cash, get(1,'open'))
        free = cash - debit
        stop = D('.85')*buy
        detail.update(debit=debit, free=free, held_units=units, stop=stop)
        for t in range(1,50):
            if t == 24:
                # This block executes before any D+24 bar or the ordinary D+25 exit.
                requested = False
                if 49 < end and get(18,'pick') == sym:
                    cap = min(D('.62'), free/10)
                    for h, field in [(17,'close'),(19,'open')]:
                        lot = fit(free, get(h, field))
                        detail['checks'].append(dict(hour=h, field=field, cap=cap,
                                                     units=lot[0] if lot else None))
                        if lot is None:
                            break
                    else:
                        requested = True
                detail['assessment'] = requested
            op = get(t,'open')
            if t == 25:
                if not requested:
                    return sell(op,t,'ordinary')
                detail['actual_renewal'] = True
            if t == 49:
                return sell(op,t,'expiry')
            if get(t,'low') <= stop:
                return sell(min(stop,op),t,'stop')
            if not D('.10') <= rounded(get(t,'close'), False)*units <= 10:
                raise ValueError('ineligible mark')
        raise AssertionError('expiry missing')
    except (KeyError, ValueError):
        return dict(detail,status='withheld')


def cases():
    labels = []
    def check(label, truth):
        assert truth, label
        labels.append(label)
    fixture = invented()
    def change(*edits):
        return {**fixture, **{(t,k):v if k == 'pick' else D(v) for t,k,v in edits}}
    best = max(t for t in range(6,25,6) if t+1 < 24)
    check('latest repeat with normal price gates before assessment', best == 18 and 24+1 == 25)
    base = run(fixture)
    check('one deferment only', base['sale'] == 49 and base['next_review'] == 54)
    check('two checks in chronological order',
          [(r['hour'],r['field']) for r in base['checks']] == [(17,'close'),(19,'open')])
    skip = run(change((18,'pick','B')))
    check('newest pick cannot rescue mismatch', not skip['assessment'] and skip['sale'] == 25 and skip['next_review'] == 30)
    check('blank repeat fails', run(change((18,'pick','')))['status'] == 'ordinary')
    check('D+24 choice irrelevant', run({k:v for k,v in fixture.items() if k != (24,'pick')}) == base)
    check('ordinary expiry at boundary blocked', run({},end=25)['status'] == 'late')
    check('renewal expiry at boundary blocked', run(fixture,end=49)['status'] == 'ordinary')
    check('renewal expiry one hour inside', run(fixture,end=50)['sale'] == 49)
    refusal = run(change((17,'close','.70')))
    check('close gate can reject', len(refusal['checks']) == 1 and refusal['sale'] == 25)
    check('opening gate can reject', run(change((19,'open','.70')))['sale'] == 25)
    smaller = run(change((17,'close','.60'), (19,'open','.60')), cash=D('6.40'))
    check('cash after debit removes full cap', smaller['sale'] == 25 and smaller['checks'][0]['cap'] < D('.60')
          and fit(D('6.40'), D('.60')) is not None)
    large = run(change((1,'open','.22'), (1,'low','.21')))
    check('hypothetical quantity cannot replace original units',
          large['held_units'] == 2 and large['checks'][-1]['units'] == 1
          and large['credit'] == 2*rounded(D('.4990'),False)*(1-FEE)-EXTRA)
    check('hypothetical checks do not debit cash twice', base['free']+base['debit'] == D(8))
    early = run(change((23,'low','.41')))
    check('stop in final completed bar precedes assessment', early['sale'] == 23 and early['assessment'] is None)
    override = run(change((24,'low','.41')))
    check('waiting-hour stop overrides but preserves request',
          override['sale'] == 24 and override['assessment'] and not override['actual_renewal'] and override['next_review'] == 30)
    check('original stop never reset', override['stop'] == base['stop'] == D('.424575'))
    check('ordinary opening precedes low', run(change((18,'pick','B'), (25,'low','.4')))['status'] == 'ordinary')
    gap = run(change((25,'open','.4'), (25,'low','.39')))
    check('S gap stops renewed lot at worse opening', gap['assessment'] and gap['sale'] == 25 and
          gap['status'] == 'stop' and gap['credit'] == rounded(D('.4'),False)*(1-FEE)-EXTRA)
    check('S opening cannot reverse preceding choice', gap['assessment'] == base['assessment'])
    check('final opening precedes low', run(change((49,'low','.30')))['status'] == 'expiry')
    check('no extra repeat even when available', run(change((42,'pick','B'),(48,'pick','B'))) == base)
    check('waiting-hour mark required', run({k:v for k,v in fixture.items() if k != (24,'close')})['status'] == 'withheld')
    unavailable = run({k:v for k,v in fixture.items() if k != (49,'open')})
    check('unresolved debit retained', unavailable['status'] == 'withheld' and
          unavailable['debit'] == base['debit'] and unavailable['credit'] is None)
    check('gap cannot be replaced with later mark',
          run({k:v for k,v in fixture.items() if k != (19,'open')})['status'] == 'withheld')
    return dict(invented_only=True, passed=len(labels), cases=labels,
                ordinary=skip, renewed=base, reduced_cap=smaller, overridden=override, renewed_gap=gap)


if __name__ == '__main__':
    print(json.dumps(cases(), indent=2, default=str))
