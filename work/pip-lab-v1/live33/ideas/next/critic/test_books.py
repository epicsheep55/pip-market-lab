"""Synthetic ledgers. No external data or pricing."""
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
PIN='f17fedf5136f92424c5a796bf63a034fa49999330988ef589dbe633a44761b44'
PROTOCOL='e6dcdb6b89008d7ab7db1f6a44290746a4b1055e2873cef6a25443335f86a8f5'
ARMS=(('kucoin',0),('kucoin',200),('binance',0),('binance',200))


def refuse(d,k,h=24):
    return dict(d=d,symbol='SOL',hours=h,feed=k[0],micro=k[1],status='open_refusal',
                cap=D('.62'),entry=d+1,exit=None,reason='open',
                units=D(0),buy=D(0),sell=D(0),debit=D(0),credit=D(0),net=D(0))


def lot(d,k,h,q,cap,early):
    f,m=k
    fee=D('.0002') if m else D(0)
    debit=q*D('100.10')+fee
    credit=q*D('21.978' if early else '109.89')-fee
    return dict(d=d,symbol='SOL',hours=h,feed=f,micro=m,status='sold',
                entry=d+1,exit=d+2 if early else d+1+h,reason='stop' if early else 'time',
                cap=cap,buy=D(100),sell=D(22 if early else 110),units=q,
                debit=debit,credit=credit,net=credit-debit)


def fixture():
    # Only one venue's balances cross $6.20. The sixth lot changes at that venue.
    balances=dict.fromkeys(ARMS,D(8))
    rows=[]
    for j,d in enumerate([0,78,108,138,168,198]):
        for k in ARMS:
            cap=min(D('.62'),balances[k]/10)
            q=D('.005') if k[0]=='kucoin' and j==5 else D('.006')
            row=lot(d,k,72 if j==0 else 24,q,cap,k[0]=='kucoin')
            if j==2 and k==('binance',200):
                row=refuse(d,k)
            balances[k]+=row['net']
            rows.append(row)
    return rows,balances


def render():
    assert sha256((HERE/'books.py').read_bytes()).hexdigest()==PIN
    assert sha256((HERE.parent/'Protocol.md').read_bytes()).hexdigest()==PROTOCOL
    assert sha256((HERE/'Witnesses.md').read_bytes()).hexdigest()=='2001b06c354bf90aed9f34c87f604df2452c89d6ec995682a7af84ba2d566fb4'
    assert sha256((HERE/'Superseded.md').read_bytes()).hexdigest()=='81c6cc6f756efe71b7691252ee2cde3562d7e090b8df8c1aa14db0bb7208a745'
    audit=runpy.run_path(str(HERE/'books.py'))['books']
    rows,balances=fixture()
    assert [r['cap'] for r in rows[-4:]]==list(map(D,['.565634','.565434','.62','.62']))
    with localcontext() as ctx:
        ctx.prec=3
        assert audit(rows,balances) is True
        assert audit(list(reversed(rows)),balances) is True
        assert audit([],dict.fromkeys(ARMS,D(8))) is True
    failures={}
    def invalid(label,records=rows,end=balances):
        try:
            audit(records,end)
        except ValueError as e:
            failures[label]=str(e)
        else:
            raise AssertionError('false acceptance '+label)
    def change(index,**patch):
        return [*rows[:index],dict(rows[index],**patch),*rows[index+1:]]

    # Even universal refusal or early settlement cannot release the shared slot.
    for mode in ('all_refused','all_early','one_refused'):
        first=[refuse(0,k,72) if mode=='all_refused' or (mode=='one_refused' and k==ARMS[3])
               else lot(0,k,72,D('.006'),D('.62'),True) for k in ARMS]
        end={k:D(8)+row['net'] for k,row in zip(ARMS,first,strict=True)}
        assert audit(first+[refuse(78,k) for k in ARMS],end)
        invalid(mode+'_hour72',first+[refuse(72,k) for k in ARMS],end)
        assert failures[mode+'_hour72']=='reservation overlap'
        if mode=='one_refused':
            assert end[ARMS[3]]==8 and all(end[k]<8 for k in ARMS[:3])
            invalid('erased_three_peer_debits',first,dict.fromkeys(ARMS,D(8)))

    mixed=[dict(r,micro=200-r['micro']) if r['d']==0 and r['feed']=='kucoin' else r for r in rows]
    invalid('mixed_cost_regimes',mixed)
    invalid('one_fee_side',change(1,credit=rows[0]['credit'],net=rows[0]['credit']-rows[1]['debit']))
    invalid('omitted_debit',change(0,debit=D(0),net=rows[0]['credit']))
    invalid('terminal_debit_omitted',end={**balances,ARMS[0]:balances[ARMS[0]]+rows[0]['debit']})
    invalid('pooled_cash',end=dict.fromkeys(ARMS,sum(balances.values())/4))
    invalid('offset_transfer',end={**balances,ARMS[0]:balances[ARMS[0]]+1,ARMS[2]:balances[ARMS[2]]-1})
    invalid('borrow_other_arm_cap',change(20,cap=rows[22]['cap']))
    invalid('cap_copied_other_fee',change(21,cap=rows[20]['cap']))
    invalid('partial_leg',rows[1:])
    invalid('missing_balance',end={k:v for k,v in balances.items() if k!=ARMS[0]})
    invalid('duplicate_leg',rows+[rows[0]])
    invalid('refused_with_entry_quantity',change(11,units=D('.001')))
    invalid('refused_records_debit',change(11,debit=D('.01')))
    invalid('refused_with_exit',change(11,exit=110))
    invalid('net_disagrees',change(0,net=D(0)))
    invalid('float_units',change(0,units=.006))
    invalid('bad_buy_tick',change(0,buy=D('100.001')))
    invalid('bad_quantity_step',change(0,units=D('.0055')))
    invalid('nonmaximal_valid',change(2,units=D('.005'),debit=D('.5005'),credit=D('.54945'),net=D('.04895')))
    invalid('unsold',change(0,status='pending'))
    invalid('stop_at_expiry',change(0,exit=73))
    invalid('premature_expiry',change(2,exit=72))
    invalid('wrong_entry',change(2,entry=2))
    invalid('fee_bool',change(0,micro=False))
    invalid('infinite_cash',end={**balances,ARMS[0]:D('Infinity')})
    assert failures['nonmaximal_valid']=='affordable quantity'
    assert failures['mixed_cost_regimes']=='purchase debit'
    assert failures['pooled_cash']=='separate terminal balances'
    assert failures['omitted_debit']=='purchase debit'
    doc=dict(synthetic=True,protocol=PROTOCOL,books=PIN,tests=sha256(Path(__file__).read_bytes()).hexdigest(),
             rows=len(rows),groups=6,refusals=1,order_independent=True,
             arms=[dict(feed=k[0],micro=k[1],terminal=str(balances[k]),sixth_cap=str(rows[n+20]['cap']))
                   for n,k in enumerate(ARMS)],rejections=failures,
             reservation='Confirmed hour 72 blocked and hour 78 allowed for all-refused, all-early, and one-refused 72-hour groups.',
             limit='Admission calendar, actual market evidence, valid refusal and whole-group completeness remain upstream checks.')
    return (json.dumps(doc,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    data=render()
    assert data==(HERE/'BookTests.json').read_bytes()
    print('Synthetic books verified',sha256(data).hexdigest())
