"""PIP-225 repeatable evidence. No market access or source import.
Default verify, or 'save' once to record findings under this folder.
"""
from pathlib import Path
import hashlib,sys,json,io,csv,itertools
from fractions import Fraction as F
import re

HERE=Path(__file__).resolve().parent
PARENT=HERE.parent
MANDATE="7a6111ed37b2d1c4c153811f4fee8f5fe9b11d92c7d1d1a3c2a4d85057f0ff66"
def digest(b):return hashlib.sha256(b).hexdigest()
def tested(x):
    if not x:raise ValueError('Independent comparison failed')
def read(path):
    tested(path.is_file() and path.resolve()==path)
    return path.read_bytes()

# schedule in 1/10,000 of USD or trade value
models={"Low":(35,3500,100,1),"Low cap check":(35,3500,50,1),
        "Standard":(50,10000,100,5),"Stress":(50,10000,100,20)}
columns={
"Flat.csv":'case shares unit_usd orders_per_side notional_usd base_per_side allowance_per_side buy_debit sell_credit round_trip_net',
"Budget.csv":'case debit_limit unit_usd whole_shares notional_usd base_commission allowance debit unspent one_more_debit',
"Currency.csv":'method dollars rate_bp calculated_usd minimum_usd cost_usd'}
def order(scenario,q,price,orders=1):
    rate,minimum,cap,extra=models[scenario]
    amount=F(q)*price
    fee=min(F(q*rate,10000) if q*rate>=orders*minimum else F(minimum*orders,10000),
            amount*cap/10000)
    residual=amount*extra/10000
    paid=amount+fee+residual
    if q==0:tested(fee==paid==residual==amount==0)
    return amount,fee,residual,paid

def flat_rows():
    # Economically identical gross amounts split into separate orders trigger extra minima.
    for label in models:
        for qty,px,k in [(10,310,1),(10,310,10),(100,1,1),(1000,10,1),(1,40,1)]:
            value,fee,other,buy=order(label,qty,px,k)
            sales=value-fee-other
            yield label,qty,px,k,value,fee,other,buy,sales,sales-buy
def budget_rows():
    for label,budget,px in itertools.product(models,(F(62,100),F(4,5),3100,40000),(100,310,1000)):
        # Exhaustively test all affordable quantities, plus one unreachable amount.
        upper=budget//px
        records=[order(label,q,px) for q in range(upper+2)]
        feasible=[q for q,r in enumerate(records) if r[-1]<=budget]
        q=feasible[-1]
        tested(feasible==list(range(q+1)))
        tested(records[q][-1]<=budget<records[q+1][-1])
        yield (label,budget,px,q,*records[q],budget-records[q][-1],records[q+1][-1])
def fx_rows():
    for label,rate,floor in (('Retain USD',F(0),0),
                            ('Manual if eligible',F(1,5),2),
                            ('Automatic if eligible',F(3),0)):
        result=40000*rate/10000
        yield label,40000,rate,result,floor,max(result,floor)
def compare(name,blob,generator):
    rows=list(csv.reader(io.StringIO(blob.decode('ascii'))))
    tested(rows[0]==columns[name].split())
    expected=list(generator())
    def one(row):
        tested(len(row)==len(rows[0]))
        return (row[0],*(F(v)for v in row[1:]))
    actual=[one(row)for row in rows[1:]]
    tested(len(set(expected))==len(actual)==len(expected))
    tested(set(actual)==set(expected))
    return {"rows":len(expected),"data_fields":len(expected)*len(rows[0]),"columns":len(rows[0]),"sha256":digest(blob)}
def run():
    x=read(PARENT/'Receipts.json')
    tested(digest(x)==MANDATE)
    pins=json.loads(x)
    tested(digest(read(PARENT/'Plan.md'))==pins['Plan.md'])
    results={}
    bad=0
    for name,fn in (("Flat.csv",flat_rows),("Budget.csv",budget_rows),("Currency.csv",fx_rows)):
        data=read(PARENT/name)
        tested(digest(data)==pins[name])
        results[name]=compare(name,data,fn)
        lines=data.splitlines()
        for edit in (b'\n'.join(lines[:-1]),b'\n'.join([*lines,lines[-1]]),
                     b'\n'.join([*lines[:-1],lines[1]]),b'\n'.join([*lines[:-1],lines[-1]+b'1']),
                     b'x'+data):
            try:compare(name,edit,fn)
            except ValueError:bad+=1
            else:raise AssertionError('bad fixture survived')
    docs={s:digest(read(HERE/s))for s in ['Challenge.md','spot_checks.py','verify.py']}
    return dict(study='PIP-225',scope='Exact rational reconstruction of all three CSV tables. No broker calls or lead calculation import.',
                lead_manifest=MANDATE,plan=pins['Plan.md'],review=docs,verified=results,
                rows=sum(a['rows']for a in results.values()),data_fields=sum(a['data_fields']for a in results.values()),
                challenge_rejections=bad,differences=0)
if __name__=='__main__':
    tested(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    tested(sys.argv[1:] in (['save'],[]))
    data=(json.dumps(run(),indent=2,sort_keys=True)+'\n').encode('ascii')
    record=HERE/'Agreement.json'
    if sys.argv[1:]==['save']:
        with record.open('xb')as f:f.write(data)
    tested(read(record)==data)
    print(data.decode('ascii'),digest(data))
