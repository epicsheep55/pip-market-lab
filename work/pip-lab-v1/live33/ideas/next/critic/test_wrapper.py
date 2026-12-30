"""Synthetic PIP-464 wrapper check. The unaltered review seal is retained before any mutation."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from copy import deepcopy
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
PRIOR='3e8d07946c7af987351e3b759bd564ba4f7d9d406f168be25fd2a5e2721d2ccc'
OLDPROOF='585f017b6c93b0c37a990a89b2eb2c831cea71d83bcd2b08b97a7b0cde6bb56d'
ORIGINAL='8f2af3cef0b4aef074e088558e8fd303e9605d9b52db0074e14d875420d9ff6f'
VALIDATED=HERE.parent/'validated.py'


def proof(pin):
    for f,digest in [(HERE/'attack_calendar.py',PRIOR),(HERE/'CalendarAttack.json',OLDPROOF),
                     (HERE.parent/'challenger.py',ORIGINAL),(VALIDATED,pin)]:
        assert sha256(f.read_bytes()).hexdigest()==digest
    fixture=runpy.run_path(str(HERE/'attack_calendar.py'))
    original,all_legs=fixture['fixture']()
    loss=fixture['LOSS']
    arms=fixture['ARMS']
    tool=runpy.run_path(str(VALIDATED))
    audited,seal=tool['audited_endpoint'],tool['seal']
    stored=deepcopy(seal(deepcopy(original)))
    without=[r for r in all_legs if r['d']!=loss]
    def invoke(reviews,records,expected):
        cash={key:D(8) for key in arms}
        for leg in records:
            cash[leg['feed'],leg['micro']]+=leg['credit']-leg['debit']
        try:
            out=audited(deepcopy(reviews),deepcopy(records),cash,expected)
        except (ValueError,AssertionError,TypeError,KeyError):
            return 'rejected'
        return 'pass' if out['passed'] else 'fail'
    assert invoke(original,all_legs,stored)=='fail'
    def change(d=loss,drop=(),**patch):
        log=deepcopy(original)
        i=d//6
        assert log[i]['d']==d
        log[i].update(patch)
        for k in drop:
            log[i].pop(k)
        return log
    tests={}
    unexpected=[]
    def case(label,log,rows=all_legs,valid_if_sealed=False):
        retained=invoke(log,rows,stored)
        try:
            local=seal(deepcopy(log))
        except (KeyError,ValueError,AssertionError,TypeError):
            rebound='rejected'
        else:
            rebound=invoke(log,rows,local)
        if retained!='rejected' or (not valid_if_sealed and rebound!='rejected'):
            unexpected.append(label)
        tests[label]=[retained,rebound]
        return rebound

    # Original omitted group attack. Every submission gets independently balanced arms.
    case('admission_disappears',original,without)
    case('prior_refusal_despite_true',change(status='prior_refusal'),without)
    case('unknown_status',change(status='omitted'),without)
    case('admitted_despite_false',change(prior_ok=(False,True,True,True)))
    case('missing_prior_flags',change(drop=('prior_ok',)))
    case('short_prior_flags',change(prior_ok=(True,)*3))
    case('integer_flags',change(prior_ok=(1,True,True,True)))
    case('list_flags',change(prior_ok=[True]*4))
    case('late_clock',change(known_by=loss*3600+1801))
    case('early_clock',change(known_by=loss*3600+1799))
    case('float_clock',change(known_by=float(loss*3600+1800)))
    case('missing_clock',change(drop=('known_by',)))
    case('float_day',[dict(r,d=float(loss)) if r['d']==loss else r for r in original])
    case('bool_day',[dict(r,d=False) if r['d']==0 else r for r in original])
    case('duplicate_day',[*original[:8],original[7],*original[9:]])
    case('missing_day',original[:11]+original[12:])
    case('wrong_signal',change(kucoin=('ETH',24)))
    case('float_hold',change(kucoin=('SOL',24.0),binance=('SOL',24.0)))
    case('blank_with_nonzero_hold',change(6,kucoin=('',24),binance=('',24)))
    case('unrecognized_symbol',change(6,kucoin=('UNK',24),binance=('UNK',24),status='reserved'))
    case('unrecognized_hold',change(6,kucoin=('SOL',48),binance=('SOL',48),status='reserved'))
    case('forged_fee_arms',original,[dict(r,micro=200-r['micro']) if r['d']==loss else r for r in all_legs])
    # At hour 6 the first intent still blocks another matching nomination.
    agree=dict(kucoin=('SOL',24),binance=('SOL',24))
    case('blank_before_reserved',change(6,status='reserved'))
    case('disagreement_before_reserved',change(6,status='reserved',kucoin=('SOL',24)))
    case('reserved_with_gate',change(6,status='prior_refusal',prior_ok=(False,)*4,**agree))
    case('after_reservation',change(30,status='reserved',**agree))
    case('late_before_gate',change(8730,status='prior_refusal',prior_ok=(False,)*4,**agree))
    case('manufactured_gate_on_blank',change(6,prior_ok=(True,)*4))
    # Replaced gate outcomes are internally consistent but cannot replace a trusted seal.
    forged=case('coherent_refusal',change(status='prior_refusal',prior_ok=(False,)*4),without,True)
    for name,log in [('real_reserved',change(6,status='reserved',**agree)),
                     ('real_disagreement',change(6,status='disagree',kucoin=('SOL',24))),
                     ('real_refusal',change(30,status='prior_refusal',prior_ok=(True,True,True,False),**agree)),
                     ('real_late',change(8730,status='late',**agree))]:
        if case(name,log,valid_if_sealed=True)!='fail':
            unexpected.append(name+'_valid_case_lost')
    if invoke(original,all_legs,None)!='rejected':
        unexpected.append('no_seal')
    assert seal(original)==stored
    return dict(synthetic=True,driver=pin,attack=PRIOR,old_proof=OLDPROOF,source=sha256(Path(__file__).read_bytes()).hexdigest(),
                keys=['retained_original','recomputed_from_mutation'],intact='fail',cases=tests,issues=unexpected,
                coherent_forgery_with_recomputed_seal=forged,
                limit='A seal supplied by the same party as a replaced calendar cannot authenticate its gate evidence.')


def render(pin):
    return (json.dumps(proof(pin),separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    prior=(HERE/'WrapperTests.json').read_bytes()
    pin=json.loads(prior)['driver']
    assert render(pin)==prior
    print('Synthetic wrapper check',sha256(prior).hexdigest())
