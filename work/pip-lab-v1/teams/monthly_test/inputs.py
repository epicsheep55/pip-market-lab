"""Turn private observations into unit returns. No network, no raw-price output."""
from pathlib import Path
import csv, hashlib, io, json, sys
from decimal import Decimal as D, getcontext
from math import prod
P=Path(__file__).resolve().parent
M=P.parents[1]/'multi_asset'
sys.path.insert(0,str(M/'vendor'))
import pyarrow.parquet as pq
getcontext().prec=42
assert sys.version_info[:2]==(3,12)

def check(x,why):
    if not x:raise ValueError(why)
def rows(name):
    with (P/name).open(encoding='utf8',newline='') as f:return list(csv.DictReader(f))
def save(name,fields,data):
    f=io.StringIO(newline='')
    w=csv.writer(f,lineterminator='\n')
    w.writerow(fields.split())
    w.writerows(data)
    dest=P/name
    b=f.getvalue().encode()
    if dest.exists():check(dest.read_bytes()==b,'unexpected change '+name)
    else:dest.write_bytes(b)
def sha(b):return hashlib.sha256(b).hexdigest()
def verify(lock):
    for name,digest in json.loads((P/lock).read_text())['files'].items():
        check(sha((P/name).read_bytes())==digest,'changed '+name)
def local():
    verify('Freeze.json')
    reg=[r for r in rows('../december_three/Register.csv') if int(r['rank'])<=3]
    check(len(reg)==30 and len(set((r['year'],r['ticker']) for r in reg))==30,'roster')
    dates=[r['Date'] for r in rows('../../multi_asset/Adjusted.csv')]
    symbols=sorted(set(r['ticker'] for r in reg)&set(pq.read_schema(M/'Daily.parquet').names))
    t=pq.read_table(M/'Daily.parquet',columns=['Date']+symbols,use_threads=False)
    ix={v.date().isoformat():i for i,v in enumerate(t['Date'].to_pylist())}
    check(len(ix)==t.num_rows and set(dates)<=ix.keys(),'calendar')
    records={}; ends={}
    for r in reg:
        year,k,a,b=r['year'],r['ticker'],r['start'],r['end']
        days=[d for d in dates if a<=d<=b]
        listed=list({d[:7]:d for d in days}.values())
        check(len(listed)==13 and listed[0]==a and listed[-1]==b and r['published']<a,'calendar mismatch')
        ends[year,k]=listed
        if k in symbols:
            series={d:D(str(t[k][ix[d]].as_py())) for d in days}
            check(all(x.is_finite() and x>0 for x in series.values()),'invalid adjusted series')
            records[year,k]=[series[d]/series[a] for d in listed]
    check(len(records)==12,'coverage changed')
    return reg,ends,records
def relevant(q,y,k):return q['year']==y and q['ticker']==k

def capture(sample):
    """Input keys ticker+year, cents for 13 Real observations then adjusted start and end."""
    reg,ends,records=local()
    actions=rows('cash_dates/Action.csv')
    cov=rows('cash_dates/Coverage.csv')
    primary=[]; yields=[]; receipts=[]
    for r in reg:
        y,k=r['year'],r['ticker']
        key=k+y
        dates=ends[y,k]
        events=[q for q in actions if relevant(q,y,k)]
        cover,=[q for q in cov if relevant(q,y,k)]
        def splits(d):return prod(int(q['split_factor']) for q in events if q['ex_date']<=d)
        cash=[q for q in events if D(q['cash_per_share'])>0]
        check(len(cash)==int(cover['dividend_count']) and splits(dates[-1])==int(cover['end_shares_per_entry_share']),'actions')
        check(sum(splits(q['ex_date'])*D(q['cash_per_share']) for q in cash)==D(cover['entitled_usd_per_entry_share']),'cash')
        if (y,k) in records and not cash:
            source='dated archive'
            values=records[y,k]
            url='../../multi_asset/Source.md'
            digest=sha((M/'Daily.parquet').read_bytes())
            adjusted=(values[-1]-1)*100
            alo=ahi=adjusted
        else:
            source='month labels'
            obs=sample.pop(key)
            check(len(obs)==15 and all(type(x)==int and x>0 for x in obs),'13 required closes '+key)
            url=f'https://www.digrin.com/stocks/detail/{k}/price'
            digest=sha(','.join(map(str,obs)).encode('ascii'))
            values=[D(splits(d)*v)/obs[0] for d,v in zip(dates,obs[:13],strict=True)]
            adjusted=(D(obs[14])/obs[13]-1)*100
            alo=(D(2*obs[14]-1)/(2*obs[13]+1)-1)*100
            ahi=(D(2*obs[14]+1)/(2*obs[13]-1)-1)*100
            for q in cash:
                amount=D(q['cash_per_share'])*100*splits(q['ex_date'])/obs[0]
                yields.append([y,k,q['ex_date'],q['pay_date'],str(amount)])
        check(values[0]==1 and min(values)>0,'bad scaling')
        for i,(day,v) in enumerate(zip(dates,values,strict=True)):
            primary.append([y,k,i,day,str(v),source])
        receipts.append([y,k,source,url,digest,str(adjusted),str(alo),str(ahi)])
    check(not sample and len(yields)==62,'wrong sample')
    save('Factors.csv','year ticker month day price_factor source',primary)
    save('Yields.csv','year ticker ex_date pay_date yield_on_entry',yields)
    save('Sources.csv','year ticker kind link digest adjusted_pct min_pct max_pct',receipts)
if __name__=='__main__':
    if sys.argv[1:]==['private-observations']:capture(json.load(sys.stdin))
    else:print(len(local()[2]),'dated issuer-years')
