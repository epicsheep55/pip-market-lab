from pathlib import Path
from decimal import Decimal as D
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import review as r
mine=r.HERE/'Timing.json'
theirs=r.RUN/'TimingLedger.csv'
evidence=json.loads(mine.read_text(encoding='utf8'))
expected={(key,m['day']):m for key,x in evidence.items() for m in x['by_month']}
assert len(expected)==480
max_delta=D(0)
for rec in r.rows(theirs):
    key=rec['cost']+'/'+{'current':'current','previous':'prior'}[rec['quantity_at']]
    row=expected.pop((key,rec['day']))
    assert D(rec['paid'])==D(row['paid'])
    for k,want in [('net',D(row['net'])),('due',D(row['receivable'])),
                   ('cash_before_bill',D(row['cash'])+D(row['paid']))]:
        delta=abs(D(rec[k])-want)
        max_delta=max(delta,max_delta)
        assert delta<=r.CENT_TOL,(key,row['day'],k,delta)
    assert rec['settlement']==(r.settlement(row['day']) if row['sales'] else '')
assert not expected
r.output('TimingMatch.json',{'rows':480,'max_delta_from_cent_display':max_delta,
         'hashes':{p.name:r.fingerprint(p) for p in (mine,theirs,Path(__file__))}})
print('Timing comparison passed for 480 month-ends.')
