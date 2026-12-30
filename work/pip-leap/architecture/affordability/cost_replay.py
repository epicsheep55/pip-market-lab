"""Replay exact entry costs and compare every row with the public exports."""
import csv,io,json,unittest
from decimal import Decimal as Dec,localcontext
from balance import *
from test_afford import Inputs,Entry
CALC='ea123311d7e64f08f9633817cb41e7a12b675fc75706e818bd06a238650824ad'

def code_check():
    doc=ROOT/'Arithmetic.json'
    require(produce.sha(doc)==CALC,'calculation inventory')
    book=produce.doc(doc)
    require(book['plan']==PLAN,'plan')
    require(set(book['inputs'])=={'amounts.py','balance.py','test_afford.py'},'inventory')
    require(all(produce.sha(ROOT/key)==sha for key,sha in book['inputs'].items()),'arithmetic changed')
    due=verify()
    t=datetime.datetime.fromisoformat(book['when']).timestamp()
    require(due['2a']<=t<due['2b'],'unexpected code timestamp')

def summary(data):
    openings=data['openings']
    for i,s in enumerate(openings,2):
        require(i==s['index'],'sequence')
    out={}
    for case in SETUPS:
        schedules=[s['accounts'][case] for s in openings if s['accounts'][case]is not None]
        common=dict(planned=len(openings),observed=len(schedules),
           fits=sum(x['within'] for x in schedules),cut=sum(x['adjusted']is not None and not x['within']for x in schedules),
           below=sum(x['adjusted']is None for x in schedules))
        require(common['observed']==common['fits']+common['cut']+common['below'],'counts')
        for style in ('direct','bridge'):
            rows=[r for r in data['rows'] if r['case']==case and r['style']==style]
            require(len(rows)==3*len(openings),'route count')
            prices=[r['outcome'] for r in rows if r['state']=='complete']
            good=sum(r['after_deposit']>0 for r in prices)
            flat=sum(r['after_deposit']==0 for r in prices)
            count=sum('size'in r for r in rows)
            require(count==3*(common['fits']+common['cut']) and count>=len(prices),'route capacity')
            common[style]=dict(scheduled=len(rows),within_after_cut=count,
                priced=len(prices),favorable=good,even=flat,unfavorable=len(prices)-flat-good,
                excluded=dict(Counter(r['state']for r in rows if r['state']!='complete')))
        out[case]=common
    return out

def capture(n):
    code_check()
    x=evaluate(n)
    return x|dict(coverage=summary(x),code=CALC)

def dec(v,scale=1,places=12):
    if v is None:return None
    with localcontext()as c:
        c.prec=130
        value=Dec(v.numerator)/Dec(v.denominator)/scale
        return format(value,f'.{places}f')
def sheet(rows):
    g=io.StringIO()
    w=csv.DictWriter(g,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    for x in rows:
        for value in x.values():
            if isinstance(value,str):
                require(not any(e in value for e in '\r\n\t') and not value.lstrip().startswith(('=','+','@')),'unsafe text')
                if value.lstrip().startswith('-'):Dec(value)
        w.writerow(x)
    return g.getvalue().encode('utf-8-sig')
def tables(data):
    marks=[];sales=[]
    for s in data['openings']:
        for name,locked in SETUPS.items():
            a=s['accounts'][name]or {}
            marks.append(dict(start=s['index'],hypothesis=name,open_time_utc_epoch=s['first_time'],
              exit_time_utc_epoch=s['second_time'],opening_slot=s['first_slot'],exit_slot=s['second_slot'],
              opening_sol_usdc=dec(s['begin']),exit_sol_usdc=dec(s['end']),
              reason_open=s['open_reason'],reason_exit=s['exit_reason'],locked_lamports=locked,
              highest_sol_mark=dec(threshold(locked)),original_micros=ORIGINAL,
              initial_fee_micros=dec(a.get('open_fee')),deposit_micros=dec(a.get('reserve')),
              original_debit_micros=dec(a.get('unadjusted')),fits_before=a.get('within'),headroom_micros=dec(a.get('headroom')),
              max_principal_micros=a.get('maximum'),used_principal_micros=a.get('adjusted')))
    for r in data['rows']:
        y=r.get('outcome',{});base=r['original'];leg=r.get('leg',{})
        sales.append(dict(start=r['index'],hypothesis=r['case'],coin=r['asset'],route=r['style'],
          original_lot_atoms=base.get('quantity'),original_sale_micros=base.get('sale'),
          status=r['state'],reason=r.get('detail'),principal_micros=r.get('size'),cut=r.get('resized'),
          lot_atoms=leg.get('quantity'),sale_micros=leg.get('sale'),fee_exit_micros=dec(y.get('exit_fee')),
          price_difference_micros=y.get('before_charges'),after_fees_micros=dec(y.get('after_fees')),
          available_change_micros=dec(y.get('after_deposit')),min_sale_micros=y.get('break_even'),outcome=y.get('result')))
    return {'Openings.csv':sheet(marks),'Sales.csv':sheet(sales)}

if __name__=='__main__':
    base=ROOT.parents[1]
    manifest=(base/'Checksums.txt').read_text(encoding='utf8')
    for line in manifest.splitlines():
        digest,name=line.split('  ',1)
        file=base/name
        require(file.resolve()==file and file.is_relative_to(base) and produce.sha(file)==digest,'archive check')
    report=base/'Cost.json'
    doc=capture(produce.doc(report)['through'])
    require(compact(doc)==produce.read(report),'calculation reproduction')
    for name,contents in tables(doc).items():
        require(contents==produce.read(base/name),'table verification')
    print('Replayed',len(doc['openings']),'openings and',len(doc['rows']),'rows including missing prices')
    unittest.main()
