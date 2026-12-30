"""Compare the two full implementations field by field without modifying either."""
from pathlib import Path
import csv,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prices import HOME,NAMES,save,digest,must
from account import compose,can_debit,values,Lot,weekly,DAY
from datetime import date
from fractions import Fraction
from collections import Counter
ALT=HOME.parent/'teams'/'places_verifier'
def parse(base,name):return list(csv.DictReader((base/name).read_text().splitlines()))
def rows(data,columns):return Counter(tuple(r[t] for t in columns)for r in data)
def verify(mode):
    records,artifacts=compose('check')
    save('Computed.json',artifacts,'check')
    other=json.loads((ALT/'Summary.json').read_bytes())
    seen=set()
    pairs=dict(final='ending_cash',net='net',wins='wins',fees='costs',sales='sales',rejected='rejected',
               missing='missing_exits',gross='gross_change',peak='peak_equity',without_best='without_best_sale_net',
               without_year='without_best_year_net')
    for a in records:
        key=a['mode']+('-'+a['excluded']if a['excluded']else '')
        ref=other[a['window']][a['cost']][key]
        seen.add((a['window'],a['cost'],key))
        for k,v in pairs.items():must(a[k]==ref[v],str((key,k,a[k],ref[v])))
        must(a['worst_usd_micro']==ref['drawdown']['by_amount']['loss'],'dollar DD')
        must(abs(a['drawdown_pct']-ref['drawdown']['by_percent']['percentage'])<0.00000001,'DD percent')
        must(a['net']==a['gross']-a['fees'] and a['peak']>=a['final'] and a['max_positions']<=3,'identity')
        must(a['net']==sum(a['per_asset'].values())==sum(a['per_year'].values()),'attribution')
    must(len(records)==len(seen)==72,'accounts')
    ours='window cost mode excluded '
    theirs='period cost rule excluded '
    sums={}
    for name,alias,ca,cb in [('Sales','Sales','ticker entry exit reason stake gross net costs fixed credit sequence elapsed',
                'name entry exit reason principal gross net costs fixed credit sequence elapsed_days'),
             ('Daily','Closes','date equity cash positions','day equity cash lots'),
             ('Declined','Rejected','date ticker free settled required','day name cash settled debit')]:
        a=parse(HOME,name+'.csv');b=parse(ALT,alias+'.csv')
        sums[name]=len(a)
        if name=='Sales':
            for r in b:
                r['gross']=str(int(r['gross'])-int(r['principal']))
                r['reason']={'opening_stop':'gap','low_stop':'stop','final':'end'}.get(r['reason'],r['reason'])
        if name=='Declined':
            must(all(10*int(r['required'])>int(r['settled']) for r in a),'refusals')
        x=rows(a,(ours+ca).split());y=rows(b,(theirs+cb).split())
        must(x==y,str((name,len(a),len(b),list((x-y).keys())[:1],list((y-x).keys())[:1])))
    # Direct boundaries with exact integer division and trigger-gap arithmetic.
    for bps,fee,minimum in [(20,3100,6262000),(50,6200,6324000)]:
        need=620000+2*fee
        for d in [-1,0,1]:
            must(can_debit(620000,fee,minimum+d,need)==(d>=0),'ten percent')
            must(can_debit(620000,fee,minimum,need+d)==(d>=0),'cash')
        lot=Lot(date(2024,1,1),123457,620000)
        gross,net,credit=values(lot,Fraction(lot.px*85,100),bps,fee)
        must(gross==-93000 and net<gross and net==credit-need,'stop')
    inputs={p.name:digest(p.read_bytes())for p in [ALT/k for k in ['Sales.csv','Summary.json','Closes.csv','Rejected.csv','replay.py','Verification.json']]}
    summary={'checked':sums,'accounts':len(records),'summary_fields':len(pairs)+2,'operator':artifacts,
             'other':inputs,'boundary_checks':14,'matched':True,'verifier':digest(Path(__file__).read_bytes())}
    print(sums,save('Match.json',summary,mode))
if __name__=='__main__':verify(sys.argv[1])
