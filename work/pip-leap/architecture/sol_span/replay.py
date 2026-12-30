PROTOCOL='e972610a3d6f83e280ca15d1470d7131958dc63ee53a783f94326775f15bef37'
WINDOWS='bebeb0e69c796f0bb0cc95e0f372d4adeb808f8673146d575aa2eb77e8fa0e2c'
RESULTS='821f1f81710f7a73f333d4626c5bf8c44e55d89399c2c01675d02c53204bfce6'
from measure import *
from pathlib import Path
from hashlib import sha256
import csv,io,json,sys
BASE=Path(__file__).resolve().parent
def sha(b):return sha256(b).hexdigest()
def read(k):
    q=BASE/k
    need(q.resolve()==q and q.parent==BASE and q.is_file()and q.stat().st_size<4_000_000)
    return q.read_bytes()
def cents(n):
    k=abs(n)
    return ('-'if n<0 else'')+str(k//10**15)+'.'+str(k%10**15).zfill(15)
def csv_bytes(days):
    b=io.StringIO();w=csv.writer(b)
    header=['iso_date_utc','direction','entry_open','short_open','long_open','bp_per_leg','lamports_per_leg','bounds_met','short_cents','long_cents','long_minus_short_cents']
    w.writerow(header)
    for row in days:
        values=[row['date'],row['direction']]+[f'{row[k]//10**8}.{row[k]%10**8:08d}'for k in ('open','short','final')]
        for (rate,fee),c in zip(OPTIONS,row['cases'],strict=True):
            w.writerow(values+[rate,fee,int(c['possible']),cents(c['short']['net']),cents(c['long']['net']),cents(c['advantage'])])
    return b.getvalue().encode('utf-8-sig')
def verify():
    for k,expected in [('Windows.json',WINDOWS),('Results.json',RESULTS),('Protocol.json',PROTOCOL),
       ('Cross-check.json','7efe566e0523d62f4faee0c3a19e3600206edfc8782247793443763f3a68dbb0')]:
        need(sha(read(k))==expected,'digest '+k)
    days=json.loads(read('Windows.json'));all_data=json.loads(read('Results.json'))
    s=json.loads(read('Protocol.json'))['rules']
    need(len(s['inputs'])==50 and s['principal']==P and s['options']==[list(x)for x in OPTIONS])
    for code,d in s['code'].items():need(sha(read(code))==d,'protocol code')
    need(len(days)==815 and all(x['valid']for x in days),'dates')
    for i,r in enumerate(days):
        need(r['date']==(DAY0+timedelta(days=i)).isoformat()and r['index']==i)
        start,end=r['open'],r['final']
        need(all(positive(r[z])for z in ('open','short','final')))
        for opt,c in zip(OPTIONS,r['cases'],strict=True):
            rate,fee=opt
            u=coin(P,start,rate)
            need(c['quantity']==u)
            bounds=feasible(start,proceeds(u,start,rate),fee)
            need(c['checks']==bounds and c['possible']is all(bounds.values()))
            for label,p,j in [('short',r['short'],4),('long',end,172)]:
                raw=proceeds(u,p,rate)
                v=(raw-P)*T-2*fee*end
                need(c[label]==dict(net=v,received=raw,triggered=False,index=j,over=100*v< -15*C))
            need(c['advantage']==c['long']['net']-c['short']['net'])
    need(all_data['metrics']==report(days)and all_data['source']==PROTOCOL and all_data['tape']==WINDOWS,'result')
    return days,all_data
if __name__=='__main__':
    for k,v in json.loads(read('Hashes.json')).items():need(sha(read(k))==v,'manifest')
    days,doc=verify()
    need(csv_bytes(days)==read('Reference.csv'),'csv')
    print('Verified',len(days),'dates and',len(days)*10,'returns in five cost settings')
    print('Primary conditions met',doc['metrics']['passed'])
