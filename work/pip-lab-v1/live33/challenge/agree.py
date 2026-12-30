"""Match two independent receipts to PIP-464 without repricing or sharing account code."""
from pathlib import Path
from itertools import product
from fractions import Fraction as Q
from collections import defaultdict
import sys,runpy

HERE=Path(__file__).resolve().parent
c=runpy.run_path(str(HERE/'cross.py'))
d=c['d']
LAB,OLD,IDEAS,FEEDS,WINDOWS,load,save,pinned,digest=(
    d[k] for k in 'LAB OLD IDEAS FEEDS WINDOWS load save pinned digest'.split())
fp=c['fingerprint']
PINS={
    HERE/'Blind.json':'546717b8b5006afae58199d456c4ddd54ece8002b1c56d770e980d2fec1ef82d',
    IDEAS/'Run.json':'a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562',
    IDEAS/'Results.csv':'b752be3aaad1be2ec8c5b1f49641bf42665f84345bc7108394b75fffc3e5e820',
    IDEAS/'Sales.csv':'8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9',
    IDEAS/'Reviews.csv':'6a9d530ef185f7e793a5007279d0b2a74f4611bd6ac4d1be9db1640b11ccbfe0'}

def compare(create=False):
    inputs=pinned(PINS|c['PINS'])
    blind=load(HERE/'Blind.json')
    assert blind['code']==digest(HERE/'cross.py')
    assert blind['fields']==dict(summary=c['SUMMARY'],sales=c['SOLD'],reviews=c['REV'])
    labels='window signal execution micro'.split()
    tables={}
    for filename in ('Results','Reviews','Sales'):
        table=defaultdict(list)
        for row in c['strict_rows'](IDEAS/(filename+'.csv')):
            table[tuple(row[x] for x in labels)].append(row)
        tables[filename]=table
    cases=tables['Results']
    assert set(cases)==set(product(WINDOWS,FEEDS,FEEDS,('0','200')))
    crosses={k for k in cases if k[1]!=k[2]}
    assert crosses==tables['Sales'].keys()==tables['Reviews'].keys() and len(crosses)==8
    old=d['group'](OLD/'Accounts.csv')
    raw=d['group'](OLD/'Reviews.csv')
    external={}
    totals=dict(reviews=0,closed=0,stops=0)
    for k,rows in cases.items():
        w,s,e,m=k
        report,=rows
        external[k]=report
        acct,=old[w,e,m]
        for name in ('control','passive'):
            assert Q(acct[name])==Q(report[name])
        if s==e:
            for name in 'cash gross cost no_best no_asset sales stops unresolved missing'.split():
                assert Q(report[name])==Q(acct[name]),(k,name)
            assert report['top']==acct['top'] and Q(report['cash'])-Q(report['no_best'])==Q(report['best'])
            for name in ('blank','busy','late','open','close'):
                assert int(report[name])==sum(x['status']==name for x in raw[w,e,m])
            assert len(raw[w,e,m])==int(report['reviews'])
            continue
        target=blind['cases']['|'.join(k)]
        for kind,content in [('summary',rows),('sales',tables['Sales'][k]),('reviews',tables['Reviews'][k])]:
            assert fp(content,blind['fields'][kind])==target[kind],(k,kind)
        totals['reviews']+=len(tables['Reviews'][k])
        totals['closed']+=len(tables['Sales'][k])
        totals['stops']+=sum(x['reason']=='stop' for x in tables['Sales'][k])
    assert all(blind[k]==v for k,v in totals.items())
    receipt=dict(study='PIP-470',primary='PIP-464',complete=True,inputs=inputs,
                 method='Separate rational account / published decimal account',
                 matched=16,original=dict(accounts=8,sales=564,reviews=9744,stops=20),
                 crossed=dict(accounts=8,sales=totals['closed'],reviews=totals['reviews'],stops=totals['stops']),
                 all_purchase_terms_matched=True,all_durations_matched=True,missing=0,unresolved=0,
                 fresh_sales=0,live_permission=False)
    return save('Agreement.json',receipt,create),external

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--seal'])
    print(compare(bool(sys.argv[1:]))[0])
