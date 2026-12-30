"""Synthetic decision-calendar audit. No market frames. V1 reproduces the pinned driver."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
PIN='8f2af3cef0b4aef074e088558e8fd303e9605d9b52db0074e14d875420d9ff6f'
DRIVER=HERE.parent/'challenger.py'
ARMS=[(f,m) for f in ('kucoin','binance') for m in (0,200)]
LOSS=1950


def fixture():
    events={2184*b+78*i for b in range(4) for i in range(25)}|{LOSS}
    logs=[]
    records=[]
    for d in range(0,8736,6):
        slot=('SOL',24) if d in events else ('',0)
        r=dict(d=d,known_by=3600*d+1800,kucoin=slot,binance=slot,status='blank')
        if d in events:
            r.update(status='admitted',prior_ok=(True,)*4)
            for f,m in ARMS:
                charge=D('.0002') if m else D(0)
                debit=D('.6006')+charge
                credit=D('.47952' if d==LOSS else '.605394')-charge
                records.append(dict(d=d,symbol='SOL',hours=24,feed=f,micro=m,
                    status='sold',net=credit-debit,cap=D('.62'),entry=d+1,exit=d+25,
                    units=D('.006'),buy=D(100),sell=D(80 if d==LOSS else 101),
                    debit=debit,credit=credit,reason='time'))
        logs.append(r)
    return logs,records


def cases(call):
    review,book=fixture()
    smaller=[r for r in book if r['d']!=LOSS]
    idx=LOSS//6
    def amend(**patch):
        return [*review[:idx],dict(review[idx],**patch),*review[idx+1:]]
    def submit(log,rows):
        # Balance repairs are intentional. They must not make a deleted group invisible.
        cash={k:D(8) for k in ARMS}
        for r in rows:
            cash[r['feed'],r['micro']]+=r['credit']-r['debit']
        try:
            x=call(log,rows,cash)
        except (AssertionError,ValueError,KeyError,TypeError) as exc:
            return dict(rejected=True,why=type(exc).__name__+' '+str(exc))
        return dict(rejected=False,passed=x['passed'],first_count=x['counts'][0],
                    first_floor=str(x['floors'][0]),first_remaining=str(x['protected'][0]))
    moved=[dict(r,micro=200-r['micro']) if r['d']==LOSS else r for r in book]
    # Keep the counts equal but swap the result fields across the two charges.
    retag=[dict(r,d=LOSS+6,entry=LOSS+7,exit=LOSS+31) if r['d']==LOSS else r for r in book]
    return {
        'intact':submit(review,book),
        'removed_group':submit(review,smaller),
        'missing_review':submit(review[:idx]+review[idx+1:],smaller),
        'duplicated_review':submit(amend(d=LOSS-6),book),
        'shifted_review':submit(amend(d=LOSS+1),book),
        'shifted_booking':submit(review,retag),
        'cross_fee_swap':submit(review,moved),
        'false_refusal_plus_removal':submit(amend(status='prior_refusal'),smaller),
        'admitted_failed_gate':submit(amend(prior_ok=(True,False,True,True)),book),
        'bad_availability':submit(amend(known_by=LOSS*3600+3600),book),
        'invalid_status_plus_removal':submit(amend(status='omitted'),smaller),
        'coherent_forgery':submit(amend(status='prior_refusal',prior_ok=(False,)*4),smaller),
    }


def render():
    assert sha256(DRIVER.read_bytes()).hexdigest()==PIN
    data=cases(runpy.run_path(str(DRIVER))['endpoint'])
    assert data['intact']['passed'] is False
    assert all(data[k]['rejected'] for k in ('removed_group','missing_review','duplicated_review',
               'shifted_review','shifted_booking','cross_fee_swap'))
    doc=dict(synthetic=True,driver=PIN,test=sha256(Path(__file__).read_bytes()).hexdigest(),
             altered_decision=LOSS,rows=404,remaining=400,balanced_all_cases=True,cases=data,
             limit='A fully forged gate and review need independent admission evidence. This targets exported endpoint consistency, not the in-memory signal generator.',
             proposed='Derive review status from typed clock, both nominations, reservation, horizon and four boolean prior gates. Compare to an authenticated calendar before joining records.')
    return (json.dumps(doc,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    result=render()
    assert result==(HERE/'CalendarAttack.json').read_bytes()
    print('Synthetic calendar audit',sha256(result).hexdigest())
