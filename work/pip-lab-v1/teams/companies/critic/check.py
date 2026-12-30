"""PIP-224. Integer-only decision test and exact cash yield breakpoints."""
import csv, datetime, decimal, hashlib, io, json, sys
from fractions import Fraction as Q
from pathlib import Path
assert __debug__ and sys.version_info[:2]==(3,12)
here=Path(__file__).resolve().parent
def sha(b):
    return hashlib.sha256(b).hexdigest()
def serialize(x):
    return (json.dumps(x,indent=2,ensure_ascii=True,sort_keys=True,allow_nan=False)+'\n').encode('ascii')
def display(x,digits=7):
    return f'{decimal.Decimal(x.numerator)/decimal.Decimal(x.denominator):.{digits}f}'
def inputrows():
    d=csv.DictReader(io.StringIO((here/'Extract.csv').read_text(encoding='utf-8')))
    data={}
    for r in d:
        for k in d.fieldnames[4:-2]:
            r[k]=int(r[k])
            assert r[k]>0
        ticker=r['issuer']
        end=datetime.date.fromisoformat(r['fiscal_end'])
        filed=datetime.date.fromisoformat(r['filed'])
        assert end<filed and filed<datetime.date(2026,12,29)
        assert datetime.datetime.fromisoformat(r['accepted_as_displayed']).date()<=filed
        assert ticker in {'GOOGL','NVDA'}
        assert r['split_multiplier']==(10 if ticker=='NVDA' and end.year<=2024 else 1)
        assert r['filing'].endswith(end.strftime('-%Y%m%d.htm'))
        assert r['index'].rsplit('/',1)[0]==r['filing'].rsplit('/',1)[0]
        assert (ticker,end.year) not in data
        data[ticker,end.year]=r
    assert len(data)==8
    assert data['GOOGL',2022]['diluted_as_filed']==6881+6278
    assert data['GOOGL',2023]['diluted_as_filed']==6799+5923
    return data
def price(cash,shares):
    # cents c > 0.  (cash/shares)/(c/100) >= 3/100
    q=Q(cash*10000,3*shares)
    c=q.numerator//q.denominator
    assert c>0
    assert Q(cash,shares)/Q(c,100)>=Q(3,100)>Q(cash,shares)/Q(c+1,100)
    return dict(exact_usd=display(q/100,11),max_cents=c,first_higher_failing_cents=c+1)
def cash(r):
    return r['operations_cash']-r['invested_cash']
def shares(r):
    return r['diluted_as_filed']*r['split_multiplier']
def gate(a,b,subtract=False):
    x=cash(a)-(a['compensation'] if subtract else 0)
    y=cash(b)-(b['compensation'] if subtract else 0)
    flags={'sales_up':b['revenue']>a['revenue'],
           'margin_held':b['operating']*a['revenue']>=a['operating']*b['revenue'],
           'cash_per_share_positive_and_up':y>0 and y*shares(a)>x*shares(b)}
    return dict(**flags,financials_pass=all(flags.values()))
def run():
    rows=inputrows()
    res=[]
    for (company,year),r in rows.items():
        d={'symbol':company,'FY':year,'filed':r['filed'],'end':r['fiscal_end'],
           'cash_less_investment_millions':cash(r),'diluted_normalized_millions':shares(r),
           'cash_per_diluted_share':display(Q(cash(r),shares(r)),11),
           'operating_margin_pct':display(Q(r['operating']*100,r['revenue'])),
           'compensation_as_pct_of_sales':display(Q(100*r['compensation'],r['revenue'])),
           'cash_after_compensation_per_share':display(Q(cash(r)-r['compensation'],shares(r)),11)}
        a=rows.get((company,year-1))
        if a:
            d.update(gate(a,r))
            d.update(cash_per_share_growth_pct=display((Q(cash(r)*shares(a),cash(a)*shares(r))-1)*100),
                     margin_change_bp=display((Q(r['operating'],r['revenue'])-Q(a['operating'],a['revenue']))*10000),
                     revenue_change_pct=display((Q(r['revenue'],a['revenue'])-1)*100),
                     illustrative_normalized_price=price(cash(r),shares(r)),
                     illustrative_as_filed_price=price(cash(r),r['diluted_as_filed']),
                     sensitivity_after_compensation=gate(a,r,True),valuation=None)
        res.append(d)
    return res
def verify():
    values=run()
    pins={n:sha((here/n).read_bytes()) for n in ['check.py','Protocol.md','Extract.csv']}
    output=serialize({'input_digests':pins,'records':values})
    assert len(sys.argv)==2 and sys.argv[1] in ('check','seal')
    target=here/'Independent.json'
    if sys.argv[1]=='seal':
        with target.open('xb') as fp:fp.write(output)
    assert output==target.read_bytes()
    print('SHA-256',sha(output))
    for r in values:
        if 'financials_pass' in r:
            print(r['symbol'],r['FY'],r['financials_pass'],r['operating_margin_pct'],r['margin_change_bp'],r['cash_per_diluted_share'],r['illustrative_normalized_price']['max_cents'])
if __name__=='__main__':verify()
