"""Synthetic challenge for the paired endpoint. No price, quote or ledger sources."""
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
PIN='e5247eb31066bf0fb8ea70b19aa664369e4fbd4a2dd71298dacaf4f90fbcc6f7'
B=2184
ORDER=(('kucoin',0),('kucoin',200),('binance',0),('binance',200))


def group(d,h=24,values=('.01','.02','.03','.04')):
    return [dict(d=d,symbol='SOL',hours=h,feed=f,micro=m,
                 status='open_refusal' if v is None else 'sold',net=D(v or '0'))
            for (f,m),v in zip(ORDER,values,strict=True)]


def blocks(make):
    return [row for b in range(4) for j in range(25)
            for row in group(b*B+j*78,72 if j%2 else 24,make(b,j))]


def swap(rows):
    return [dict(r,feed='binance' if r['feed']=='kucoin' else 'kucoin') for r in reversed(rows)]


def render():
    source=HERE/'endpoint.py'
    assert sha256(source.read_bytes()).hexdigest()==PIN
    check=runpy.run_path(str(source))['check']
    cases={}
    refused=[]
    def reject(name,rows):
        try:
            check(rows)
        except ValueError:
            refused.append(name)
        else:
            raise AssertionError('accepted '+name)
    def confirm(name,rows,passed,amounts,counts=(25,25,25,25)):
        expected=(passed,tuple(map(D,amounts)),counts)
        with localcontext() as ctx:
            ctx.prec=3
            got=check(iter(rows))
            assert got==expected and check(swap(rows))==expected,(name,got,expected)
        cases[name]=[got[0],list(map(str,got[1])),got[2]]
    base=blocks(lambda b,j:('.01','.02','.03','.04'))
    confirm('uniform',base,True,['.25']*4)
    confirm('empty',[],False,['0']*4,(0,0,0,0))
    confirm('one_count_short',base[:-4],False,['.25']*3+['.24'],(25,25,25,24))
    # All four individual booked-arm totals are positive, yet every paired floor is negative.
    rotating=blocks(lambda b,j:tuple('-.1' if k==j%4 else '.25' for k in range(4)))
    assert all(sum((r['net'] for r in rotating if r['d']//B==b and (r['feed'],r['micro'])==arm),D(0))>0
               for arm in ORDER for b in range(4))
    confirm('rotating_worst',rotating,False,['-2.5']*4)
    # A large result in only one block cannot repair a weak block elsewhere.
    for j,rest,outcome in [(0,'-.01',False),(1,'0',False),(2,'.00000001',True)]:
        data=blocks(lambda b,k: (('10' if k==0 else rest),)*4 if b==2 else ('.01',)*4)
        exact=['.25','.25',str(D(10)+24*D(rest)),'.25']
        confirm(('outlier_loss','outlier_zero','tiny_positive_after_peak')[j],data,outcome,exact)
    ties=blocks(lambda b,j:(('1' if j<2 else '0'),)*4)
    confirm('one_peak_only',ties,True,['2']*4)
    # A refusal reserves time and has a valid zero without erasing a peer's loss.
    extra=group(2028,72,(None,'-.25','.30','.30'))
    confirm('loss_with_refusal',base+extra,False,['0','.25','.25','.25'])
    short=base[:-4]+group(3*B+24*78,24,('1','1',None,'1'))
    confirm('refusal_not_counted',short,False,['.25']*3+['.24'],(25,25,25,24))
    all_out=group(0,72,(None,)*4)
    reject('reservation_after_refusal',all_out+group(72))
    reject('reservation_after_sale',group(0)+group(24))
    reject('block_boundary_overlap',group(B-6,72)+group(B))
    confirm('next_allowed_review',all_out+group(78),False,['.01','0','0','0'],(1,0,0,0))
    confirm('decision_clock_block',group(B-6)+group(B+24),False,['.01','.01','0','0'],(1,1,0,0))
    for h,last in [(24,8706),(72,8658)]:
        confirm('last_fitting_'+str(h),group(last,h),False,['0','0','0','.01'],(0,0,0,1))
        reject('too_late_'+str(h),group(last+6,h))
    sample=group(0)
    reject('lost_arm',sample[:-1])
    reject('duplicate',sample+[sample[0]])
    reject('absent_fee_hidden',sample[:-1]+[sample[0]])
    reject('not_a_mapping',[None])
    reject('omitted_field',[{k:v for k,v in sample[0].items() if k!='micro'},*sample[1:]])
    patches=[('negative',dict(d=-6)),('limit',dict(d=8736)),('offclock',dict(d=1)),
             ('bool_clock',dict(d=False)),('symbol',dict(symbol='BTC')),
             ('unknown',dict(symbol='OTHER')),('duration',dict(hours=72)),
             ('invalid_duration',dict(hours=48)),('fractional_duration',dict(hours=24.0)),
             ('unpaired_venue',dict(feed='both')),('fee_boolean',dict(micro=False)),
             ('fee_unknown',dict(micro=300)),('unknown_state',dict(status='pending')),
             ('refusal_win',dict(status='open_refusal')),('refusal_loss',dict(status='open_refusal',net=D('-1'))),
             ('binary_float',dict(net=.1)),('nan',dict(net=D('NaN'))),('infinity',dict(net=D('-Infinity'))),
             ('extra_field',dict(early=True))]
    for name,patch in patches:
        reject(name,[dict(sample[0],**patch),*sample[1:]])
    doc=dict(synthetic=True,endpoint=PIN,tests=sha256(Path(__file__).read_bytes()).hexdigest(),
             fields=['pass','unadjusted_floors','all_sold_counts'],cases=cases,
             swaps=len(cases),rejected=refused,
             limit='The admitted groups cannot reveal a missing entire decision. The separate calendar audit must show complete eligibility and the correct charge provenance.')
    return (json.dumps(doc,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    actual=render()
    assert actual==(HERE/'EndpointTests.json').read_bytes()
    print('Synthetic endpoint checked',sha256(actual).hexdigest())
