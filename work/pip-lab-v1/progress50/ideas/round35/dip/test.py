"""Invented one-unit lots only, UTC hour offsets from review D = 0."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
import json
import sys

assert sys.version_info[:2] == (3, 12) and __debug__
assert sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
TICK, FEE, EXTRA = D('.0001'), D('.001'), D('.0002')


def adjusted(p, buying=False):
    move = 1 + FEE if buying else 1 - FEE
    how = ROUND_CEILING if buying else ROUND_FLOOR
    return (p*move/TICK).to_integral_value(rounding=how)*TICK


def resolve(tape, x=D(0), exclusive=26):
    """Synthetic step 1, minimum funds 0.10, settled cash 8.00, no scaling."""
    out = {'check':None, 'trigger':None, 'debit':None, 'credit':None}
    def amount(t, field):
        value = tape[t][field]
        if not value.is_finite() or value <= 0:
            raise ValueError('invalid price')
        return value

    def credit(ref):
        price = adjusted(ref)
        if price < D('.10'):
            raise ValueError('ineligible sale')
        return price*(1-FEE)-x

    def complete(why, hour, ref):
        return dict(out, status=why, sale_hour=hour, credit=credit(ref),
                    next_review=(hour//6+1)*6)

    if 25 >= exclusive:
        return dict(out, status='late')
    try:
        # No price labeled D participates. Both stages require exactly one unit here.
        for t, field, refusal in [(-1, 'c', 'close'), (1, 'o', 'open')]:
            buy = adjusted(amount(t, field), True)
            units = (D('.62')-x)//(buy*(1+FEE))
            stop = buy*D('.85')
            if units != 1 or buy < D('.42') or adjusted(stop) < D('.10'):
                return dict(out, status=refusal)
        out['debit'] = buy*(1+FEE)+x
        for t in range(1, 26):
            op = amount(t, 'o')
            if t == 25 or (t == 8 and out['trigger']):
                return complete('expiry' if t == 25 else 'early', t, op)
            if amount(t, 'l') <= stop:
                return complete('stop', t, min(stop, op))
            estimate = credit(amount(t, 'c'))
            if t == 6:
                # D+6 closes at D+7. The next bar has not been inspected yet.
                out.update(check=7, estimate=estimate, trigger=estimate < out['debit'])
        raise AssertionError('missing terminal event')
    except (ValueError, KeyError):
        return dict(out, status='withheld')


def bars(six='.5010'):
    tape = {-1:{'c':D('.4990')}}
    for h in range(1, 26):
        tape[h] = {'o':D('.4990'), 'l':D('.4900'), 'c':D('.5100')}
    tape[6]['c'] = D(six)
    return tape


def test():
    passed = []
    def expect(label, check):
        assert check, label
        passed.append(label)
    base = bars()
    early = resolve(base)
    expect('six completed bars then wait one hour', early['check'] == 7 and early['sale_hour'] == 8)
    expect('raw rise still loses after fees and ticks',
           base[6]['c'] > base[1]['o'] and early['estimate'] == D('.4998996') < early['debit'])
    tie = resolve(bars('.5011'))
    expect('exact equality holds', tie['estimate'] == tie['debit'] == D('.4999995') and tie['status'] == 'expiry')
    fee = resolve(bars('.5011'), EXTRA)
    expect('fixed costs counted once each', fee['debit']-fee['estimate'] == 2*EXTRA and fee['trigger'])
    expect('no sale-hour reentry', early['next_review'] == 12 and tie['next_review'] == 30)
    expect('blank horizon gate before reading prices', resolve({}, exclusive=25)['status'] == 'late')
    expect('prior close can refuse without entry', resolve({-1:{'c':D('.72')}})['status'] == 'close')
    expect('entry rechecks price', resolve({**base, 1:{'o':D('.72')}})['status'] == 'open')
    expect('entry hour stop', resolve({**base, 1:{'o':D('.4990'), 'l':D('.40')}})['sale_hour'] == 1)
    stop = resolve({**base, 6:{'o':D('.50'), 'l':D('.424575')}})
    expect('exact sixth-hour touch preempts the check',
           stop['status'] == 'stop' and stop['check'] is None and stop['next_review'] == 12)
    rebound = resolve({**base, 7:{'o':D('.51'), 'l':D('.50'), 'c':D('.56')}, 8:{'o':D('.46')}})
    expect('future rebound cannot cancel trigger', rebound['trigger'] and rebound['estimate'] == early['estimate'])
    expect('estimate cannot be booked as sale', rebound['credit'] == D('.4590405') < rebound['estimate'])
    delay_stop = resolve({**base, 7:{'o':D('.40'), 'l':D('.39')}})
    expect('gap while waiting takes worse opening',
           delay_stop['status'] == 'stop' and delay_stop['sale_hour'] == 7 and delay_stop['trigger']
           and delay_stop['credit'] == D('.3992004'))
    expect('waiting hour still needs a mark',
           resolve({**base, 7:{'o':D('.50'), 'l':D('.49')}})['status'] == 'withheld')
    rising = resolve({**base, 8:{'o':D('.55'), 'l':D('.32')}})
    expect('scheduled opening precedes same-hour low', rising['status'] == 'early' and rising['credit'] > rising['debit'])
    expect('stop at hour eight when no early sale',
           resolve({**bars('.51'), 8:{'o':D('.55'), 'l':D('.32')}})['status'] == 'stop')
    expect('expiry opening precedes low',
           resolve({**bars('.51'), 25:{'o':D('.53'), 'l':D('.35')}})['status'] == 'expiry')
    expect('no later prices needed after early exit',
           resolve({h:row for h,row in base.items() if h <= 8}) == early)
    gap = resolve({h:row for h,row in base.items() if h != 8})
    expect('missing sale preserves debit',
           gap['status'] == 'withheld' and gap['debit'] == early['debit'] and gap['credit'] is None)
    bad = resolve({**base, 6:{'o':D('.5'), 'l':D('.49'), 'c':D('NaN')}})
    expect('invalid sixth close is unresolved', bad['status'] == 'withheld' and bad['trigger'] is None)
    return dict(invented_only=True, passed=len(passed), checks=passed, equality=tie,
                extra_fee=fee, delayed_sale=rebound, gap_stop=delay_stop,
                false_credit_excess=rebound['estimate']-rebound['credit'])


if __name__ == '__main__':
    print(json.dumps(test(), indent=2, default=str))
